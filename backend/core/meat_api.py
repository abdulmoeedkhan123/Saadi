from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone

from core.api import api_endpoint, read_json, validation_response
from core.finance_api import clean_model_field, parse_id, parse_transaction_date, unknown_fields
from core.models import (
    Animal,
    Customer,
    MeatProcessingBatch,
    MeatSale,
    MeatSaleLine,
)
from core.operations_common import record_linked_payment


def batch_data(batch):
    sold = batch.meat_sold_kg
    return {
        "id": batch.pk,
        "batch_code": batch.batch_code,
        "animal_id": batch.animal_id,
        "animal_tag": batch.animal.tag_number,
        "processing_date": batch.processing_date.isoformat(),
        "live_weight_kg": str(batch.live_weight_kg),
        "carcass_weight_kg": str(batch.carcass_weight_kg),
        "meat_output_kg": str(batch.meat_output_kg),
        "byproduct_weight_kg": str(batch.byproduct_weight_kg),
        "meat_sold_kg": str(sold),
        "meat_available_kg": str(batch.meat_available_kg),
        "expense_id": batch.expense_id,
        "notes": batch.notes,
    }


@api_endpoint("GET", "POST")
def processing_batches(request):
    if request.method == "GET":
        records = MeatProcessingBatch.objects.select_related("animal").prefetch_related(
            "sale_lines",
        )
        return JsonResponse({"results": [batch_data(record) for record in records]})

    data, error = read_json(request)
    if error:
        return error
    allowed = {
        "batch_code", "animal_id", "processing_date", "live_weight_kg",
        "carcass_weight_kg", "meat_output_kg", "byproduct_weight_kg",
        "expense_id", "notes",
    }
    error = unknown_fields(data, allowed)
    if error:
        return error
    animal_id, error = parse_id(data.get("animal_id"), "animal_id")
    if error:
        return error
    try:
        animal = Animal.objects.get(pk=animal_id, status=Animal.Status.ACTIVE)
    except Animal.DoesNotExist:
        return JsonResponse({"detail": "Active animal not found."}, status=404)
    processing_date, error = parse_transaction_date(
        data.get("processing_date"), "processing_date", timezone.localdate(),
    )
    if error:
        return error
    expense = None
    if data.get("expense_id") not in (None, ""):
        expense_id, error = parse_id(data["expense_id"], "expense_id")
        if error:
            return error
        from core.models import Expense
        try:
            expense = Expense.objects.get(pk=expense_id)
        except Expense.DoesNotExist:
            return JsonResponse({"detail": "Expense not found."}, status=404)

    batch = MeatProcessingBatch(
        batch_code=data.get("batch_code"),
        animal=animal,
        processing_date=processing_date,
        live_weight_kg=data.get("live_weight_kg"),
        carcass_weight_kg=data.get("carcass_weight_kg"),
        meat_output_kg=data.get("meat_output_kg"),
        byproduct_weight_kg=data.get("byproduct_weight_kg", "0"),
        expense=expense,
        notes=data.get("notes", ""),
        created_by=request.user,
    )
    try:
        batch.full_clean()
    except ValidationError as exc:
        return validation_response(exc)
    with transaction.atomic():
        animal = Animal.objects.select_for_update().get(pk=animal.pk)
        if animal.status != Animal.Status.ACTIVE:
            return JsonResponse({"detail": "Animal has already left active inventory."}, status=409)
        batch.animal = animal
        batch.save()
        animal.status = Animal.Status.PROCESSED
        animal.save(update_fields=["status"])
    batch = MeatProcessingBatch.objects.select_related("animal").get(pk=batch.pk)
    return JsonResponse(batch_data(batch), status=201)


def sale_data(sale):
    lines = [{
        "id": line.pk,
        "batch_id": line.batch_id,
        "batch_code": line.batch.batch_code,
        "quantity_kg": str(line.quantity_kg),
        "unit_price_per_kg": str(line.unit_price_per_kg),
        "line_total": str(line.line_total),
    } for line in sale.lines.select_related("batch").all()]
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
        records = MeatSale.objects.select_related("customer").prefetch_related(
            "lines__batch", "cashbook_entries",
        )
        return JsonResponse({"results": [sale_data(record) for record in records]})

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
        data.get("sale_date"), "sale_date", timezone.localdate(),
    )
    if error:
        return error
    raw_lines = data.get("lines")
    if not isinstance(raw_lines, list) or not raw_lines:
        return JsonResponse({"errors": {"lines": ["At least one sale line is required."]}}, status=400)

    prepared, errors = [], {}
    for index, raw in enumerate(raw_lines):
        label = f"lines[{index}]"
        if not isinstance(raw, dict):
            errors[label] = ["Each line must be an object."]
            continue
        error = unknown_fields(raw, {"batch_id", "quantity_kg", "unit_price_per_kg"})
        if error:
            errors[label] = {"detail": "Unknown line fields."}
            continue
        batch_id, error = parse_id(raw.get("batch_id"), f"{label}.batch_id")
        if error:
            errors[label] = {"detail": "A valid batch_id is required."}
            continue
        try:
            batch = MeatProcessingBatch.objects.get(pk=batch_id)
        except MeatProcessingBatch.DoesNotExist:
            errors[label] = ["Processing batch not found."]
            continue
        quantity, error = clean_model_field(MeatSaleLine, "quantity_kg", raw.get("quantity_kg"))
        if error:
            errors[label] = {"quantity_kg": ["Enter a positive quantity."]}
            continue
        price, error = clean_model_field(MeatSaleLine, "unit_price_per_kg", raw.get("unit_price_per_kg"))
        if error:
            errors[label] = {"unit_price_per_kg": ["Enter a positive price."]}
            continue
        prepared.append({"batch": batch, "quantity_kg": quantity, "unit_price_per_kg": price})
    if errors:
        return JsonResponse({"errors": errors}, status=400)

    sale = MeatSale(customer=customer, sale_date=sale_date, notes=data.get("notes", ""), created_by=request.user)
    try:
        sale.full_clean()
    except ValidationError as exc:
        return validation_response(exc)

    with transaction.atomic():
        batch_ids = sorted({line["batch"].pk for line in prepared})
        locked = {
            item.pk: item
            for item in MeatProcessingBatch.objects.select_for_update().filter(pk__in=batch_ids)
        }
        requested = {}
        for line in prepared:
            requested[line["batch"].pk] = requested.get(line["batch"].pk, Decimal("0")) + line["quantity_kg"]
        for batch_id, quantity in requested.items():
            batch = locked[batch_id]
            already_sold = sum(
                MeatSaleLine.objects.filter(batch=batch).values_list("quantity_kg", flat=True),
                Decimal("0"),
            )
            if already_sold + quantity > batch.meat_output_kg:
                return JsonResponse(
                    {"errors": {"lines": [f"Sale exceeds available meat for batch {batch.batch_code}."]}},
                    status=409,
                )
        sale.save()
        for line in prepared:
            MeatSaleLine.objects.create(sale=sale, **line)
    sale = MeatSale.objects.select_related("customer").prefetch_related("lines__batch", "cashbook_entries").get(pk=sale.pk)
    return JsonResponse(sale_data(sale), status=201)


@api_endpoint("POST")
def sale_payments(request, pk):
    return record_linked_payment(
        request,
        MeatSale,
        pk,
        "meat_sale",
        "meat_sale",
        "inflow",
        "Meat sale not found.",
    )
