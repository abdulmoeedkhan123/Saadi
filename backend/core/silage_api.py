import json
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone

from core.api import api_endpoint, read_json, validation_response
from core.finance_api import (
    clean_model_field,
    parse_id,
    parse_transaction_date,
    unknown_fields,
)
from core.models import (
    CashbookEntry,
    CropSeason,
    Customer,
    Expense,
    HarvestRecord,
    SilageBatch,
    SilageSale,
    SilageSaleLine,
)
from core.operations_common import record_linked_payment


def response_errors(response):
    return json.loads(response.content).get("errors", {})


def positive_count(value):
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    try:
        count = int(value)
    except ValueError:
        return None
    return count if count > 0 else None


def batch_data(batch):
    return {
        "id": batch.pk,
        "batch_code": batch.batch_code,
        "production_date": batch.production_date.isoformat(),
        "source_season_id": batch.source_season_id,
        "input_weight_kg": str(batch.input_weight_kg),
        "bale_count": batch.bale_count,
        "bale_weight_kg": str(batch.bale_weight_kg),
        "total_baled_weight_kg": str(batch.total_baled_weight_kg),
        "bales_sold": batch.bales_sold,
        "bales_available": batch.bales_available,
        "expense_id": batch.expense_id,
        "notes": batch.notes,
    }


@api_endpoint("GET", "POST")
def batches(request):
    if request.method == "GET":
        records = SilageBatch.objects.prefetch_related("sale_lines")
        return JsonResponse({"results": [batch_data(batch) for batch in records]})

    data, error = read_json(request)
    if error:
        return error
    allowed = {
        "batch_code",
        "production_date",
        "source_season_id",
        "input_weight_kg",
        "bale_count",
        "bale_weight_kg",
        "expense_id",
        "notes",
    }
    error = unknown_fields(data, allowed)
    if error:
        return error
    production_date, error = parse_transaction_date(
        data.get("production_date"),
        "production_date",
        timezone.localdate(),
    )
    if error:
        return error

    source_season = None
    if data.get("source_season_id") is not None:
        season_id, error = parse_id(data["source_season_id"], "source_season_id")
        if error:
            return error
        try:
            source_season = CropSeason.objects.get(
                pk=season_id,
                status=CropSeason.Status.HARVESTED,
            )
        except CropSeason.DoesNotExist:
            return JsonResponse(
                {"detail": "Harvested crop season not found."},
                status=404,
            )

    expense = None
    if data.get("expense_id") is not None:
        expense_id, error = parse_id(data["expense_id"], "expense_id")
        if error:
            return error
        try:
            expense = Expense.objects.get(pk=expense_id)
        except Expense.DoesNotExist:
            return JsonResponse({"detail": "Expense not found."}, status=404)

    batch = SilageBatch(
        batch_code=data.get("batch_code"),
        production_date=production_date,
        source_season=source_season,
        input_weight_kg=data.get("input_weight_kg"),
        bale_count=data.get("bale_count"),
        bale_weight_kg=data.get("bale_weight_kg"),
        expense=expense,
        notes=data.get("notes", ""),
        created_by=request.user,
    )
    try:
        batch.full_clean()
    except ValidationError as validation_error:
        return validation_response(validation_error)

    with transaction.atomic():
        if source_season:
            source_season = CropSeason.objects.select_for_update().get(
                pk=source_season.pk,
            )
            harvested_kg = sum(
                HarvestRecord.objects.filter(season=source_season).values_list(
                    "quantity_kg",
                    flat=True,
                ),
                Decimal("0"),
            )
            already_used_kg = sum(
                SilageBatch.objects.filter(source_season=source_season).values_list(
                    "input_weight_kg",
                    flat=True,
                ),
                Decimal("0"),
            )
            if batch.input_weight_kg > harvested_kg - already_used_kg:
                return JsonResponse(
                    {
                        "errors": {
                            "input_weight_kg": [
                                "Input exceeds the harvested crop still available."
                            ]
                        }
                    },
                    status=409,
                )
        batch.save()
    batch = SilageBatch.objects.prefetch_related("sale_lines").get(pk=batch.pk)
    return JsonResponse(batch_data(batch), status=201)


def sale_data(sale):
    lines = [
        {
            "id": line.pk,
            "batch_id": line.batch_id,
            "batch_code": line.batch.batch_code,
            "bale_count": line.bale_count,
            "unit_price": str(line.unit_price),
            "line_total": str(line.line_total),
        }
        for line in sale.lines.all()
    ]
    return {
        "id": sale.pk,
        "customer_id": sale.customer_id,
        "customer_name": sale.customer.name_en,
        "sale_date": sale.sale_date.isoformat(),
        "lines": lines,
        "total": str(sale.total),
        "total_paid": str(sale.total_paid),
        "amount_due": str(sale.amount_due),
        "payment_status": sale.payment_status,
        "currency": settings.CURRENCY_CODE,
        "notes": sale.notes,
    }


@api_endpoint("GET", "POST")
def sales(request):
    if request.method == "GET":
        records = SilageSale.objects.select_related("customer").prefetch_related(
            "lines__batch",
            "cashbook_entries",
        )
        return JsonResponse({"results": [sale_data(sale) for sale in records]})

    data, error = read_json(request)
    if error:
        return error
    error = unknown_fields(data, {"customer_id", "sale_date", "lines", "notes"})
    if error:
        return error
    customer_id, error = parse_id(data.get("customer_id"), "customer_id")
    if error:
        return error
    try:
        customer = Customer.objects.get(pk=customer_id, is_active=True)
    except Customer.DoesNotExist:
        return JsonResponse({"detail": "Customer not found or inactive."}, status=404)
    sale_date, error = parse_transaction_date(
        data.get("sale_date"),
        "sale_date",
        timezone.localdate(),
    )
    if error:
        return error
    raw_lines = data.get("lines")
    if not isinstance(raw_lines, list) or not raw_lines:
        return JsonResponse(
            {"errors": {"lines": ["At least one sale line is required."]}},
            status=400,
        )

    prepared = []
    errors = {}
    for index, raw_line in enumerate(raw_lines):
        label = f"lines[{index}]"
        if not isinstance(raw_line, dict):
            errors[label] = ["Each sale line must be an object."]
            continue
        error = unknown_fields(raw_line, {"batch_id", "bale_count", "unit_price"})
        if error:
            errors[label] = response_errors(error)
            continue
        batch_id, error = parse_id(raw_line.get("batch_id"), f"{label}.batch_id")
        if error:
            errors[label] = response_errors(error)
            continue
        try:
            batch = SilageBatch.objects.get(pk=batch_id)
        except SilageBatch.DoesNotExist:
            errors[label] = "Silage batch not found."
            continue
        bale_count = positive_count(raw_line.get("bale_count"))
        if bale_count is None:
            errors[label] = {"bale_count": ["Enter a positive whole number."]}
            continue
        unit_price, error = clean_model_field(
            SilageSaleLine,
            "unit_price",
            raw_line.get("unit_price"),
        )
        if error:
            errors[label] = response_errors(error)
            continue
        prepared.append(
            {"batch": batch, "bale_count": bale_count, "unit_price": unit_price}
        )
    if errors:
        return JsonResponse({"errors": errors}, status=400)

    sale = SilageSale(
        customer=customer,
        sale_date=sale_date,
        notes=data.get("notes", ""),
        created_by=request.user,
    )
    try:
        sale.full_clean()
    except ValidationError as validation_error:
        return validation_response(validation_error)

    with transaction.atomic():
        locked_batches = {}
        for batch_id in sorted({line["batch"].pk for line in prepared}):
            locked_batches[batch_id] = SilageBatch.objects.select_for_update().get(
                pk=batch_id,
            )
        sold_by_batch = {}
        for line in prepared:
            batch = locked_batches[line["batch"].pk]
            sold_by_batch[batch.pk] = (
                sold_by_batch.get(batch.pk, 0) + line["bale_count"]
            )
        for batch_id, sale_count in sold_by_batch.items():
            batch = locked_batches[batch_id]
            already_sold = sum(
                SilageSaleLine.objects.filter(batch=batch).values_list(
                    "bale_count",
                    flat=True,
                )
            )
            if already_sold + sale_count > batch.bale_count:
                return JsonResponse(
                    {
                        "errors": {
                            "lines": [
                                f"Sale exceeds available bales for batch {batch.batch_code}."
                            ]
                        }
                    },
                    status=409,
                )
        sale.save()
        for line in prepared:
            SilageSaleLine.objects.create(sale=sale, **line)
    sale = SilageSale.objects.select_related("customer").prefetch_related(
        "lines__batch",
        "cashbook_entries",
    ).get(pk=sale.pk)
    return JsonResponse(sale_data(sale), status=201)


@api_endpoint("POST")
def sale_payments(request, pk):
    return record_linked_payment(
        request,
        SilageSale,
        pk,
        "silage_sale",
        "silage_sale",
        CashbookEntry.EntryType.INFLOW,
        "Silage sale not found.",
    )
