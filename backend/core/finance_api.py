from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Case, DecimalField, F, Sum, When
from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_date

from core.api import (
    api_endpoint,
    apply_fields,
    read_json,
    validation_response,
)
from core.models import (
    CashbookAccount,
    CashbookEntry,
    Expense,
    InventoryItem,
    Purchase,
    PurchaseLine,
    StockMovement,
    Supplier,
)


PURCHASE_FIELDS = {"supplier_id", "purchase_date", "invoice_number", "notes", "lines"}
EXPENSE_FIELDS = {
    "expense_date",
    "category",
    "department",
    "amount",
    "supplier_id",
    "reference",
    "description",
}
PAYMENT_FIELDS = {
    "account_id",
    "amount",
    "transaction_date",
    "payment_method",
    "reference",
    "description",
    "description_ur",
}


FINANCE_MANAGER_GROUPS = {"Owner", "Manager"}


def finance_manager_error(request):
    user = request.user
    if user.is_superuser or user.is_staff or user.groups.filter(name__in=FINANCE_MANAGER_GROUPS).exists():
        return None
    return JsonResponse({"detail": "Owner or manager permission required."}, status=403)


def unknown_fields(data, allowed_fields):
    fields = sorted(set(data) - allowed_fields)
    if fields:
        return JsonResponse({"errors": {"unknown_fields": fields}}, status=400)
    return None


def parse_id(value, field_name):
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None, JsonResponse(
            {"errors": {field_name: ["A valid positive integer is required."]}},
            status=400,
        )
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None, JsonResponse(
            {"errors": {field_name: ["A valid positive integer is required."]}},
            status=400,
        )
    if parsed < 1:
        return None, JsonResponse(
            {"errors": {field_name: ["A valid positive integer is required."]}},
            status=400,
        )
    return parsed, None


def parse_transaction_date(value, field_name, default=None):
    if value is None and default is not None:
        return default, None
    if not isinstance(value, str):
        return None, JsonResponse(
            {"errors": {field_name: ["Enter a date in YYYY-MM-DD format."]}},
            status=400,
        )
    parsed = parse_date(value)
    if parsed is None:
        return None, JsonResponse(
            {"errors": {field_name: ["Enter a date in YYYY-MM-DD format."]}},
            status=400,
        )
    return parsed, None


def clean_model_field(model, field_name, value):
    try:
        return model._meta.get_field(field_name).clean(value, None), None
    except ValidationError as error:
        return None, validation_response(error)


def purchase_data(purchase):
    lines = [
        {
            "id": line.pk,
            "item_id": line.item_id,
            "sku": line.item.sku,
            "name_en": line.item.name_en,
            "name_ur": line.item.name_ur,
            "quantity": str(line.quantity),
            "unit": line.item.unit,
            "unit_cost": str(line.unit_cost),
            "line_total": str(line.line_total),
        }
        for line in purchase.lines.all()
    ]
    return {
        "id": purchase.pk,
        "supplier_id": purchase.supplier_id,
        "supplier_name": purchase.supplier.name_en,
        "purchase_date": purchase.purchase_date.isoformat(),
        "invoice_number": purchase.invoice_number,
        "notes": purchase.notes,
        "lines": lines,
        "total": str(purchase.total),
        "total_paid": str(purchase.total_paid),
        "amount_due": str(purchase.amount_due),
        "payment_status": purchase.payment_status,
        "currency": settings.CURRENCY_CODE,
        "created_by_id": purchase.created_by_id,
        "created_at": purchase.created_at.isoformat(),
    }


def prepare_purchase_lines(raw_lines):
    if not isinstance(raw_lines, list) or not raw_lines:
        return None, JsonResponse(
            {"errors": {"lines": ["At least one purchase line is required."]}},
            status=400,
        )

    prepared = []
    errors = {}
    quantity_field = PurchaseLine._meta.get_field("quantity")
    cost_field = PurchaseLine._meta.get_field("unit_cost")
    for index, raw_line in enumerate(raw_lines):
        label = f"lines[{index}]"
        if not isinstance(raw_line, dict):
            errors[label] = ["Each purchase line must be an object."]
            continue
        extra = sorted(set(raw_line) - {"item_id", "quantity", "unit_cost"})
        if extra:
            errors[label] = [f"Unknown fields: {', '.join(extra)}."]
            continue
        raw_item_id = raw_line.get("item_id")
        if isinstance(raw_item_id, bool) or not isinstance(raw_item_id, (str, int)):
            errors[label] = ["A valid positive item_id is required."]
            continue
        try:
            item_id = int(raw_item_id)
        except ValueError:
            errors[label] = ["A valid positive item_id is required."]
            continue
        if item_id < 1:
            errors[label] = ["A valid positive item_id is required."]
            continue
        try:
            item = InventoryItem.objects.get(pk=item_id, is_active=True)
        except InventoryItem.DoesNotExist:
            errors[label] = ["The inventory item does not exist or is inactive."]
            continue
        try:
            quantity = quantity_field.clean(raw_line.get("quantity"), None)
            unit_cost = cost_field.clean(raw_line.get("unit_cost"), None)
        except ValidationError as validation_error:
            errors[label] = validation_error.messages
            continue
        prepared.append(
            {
                "item": item,
                "quantity": quantity,
                "unit_cost": unit_cost,
            }
        )
    if errors:
        return None, JsonResponse({"errors": errors}, status=400)
    return prepared, None


@api_endpoint("GET", "POST")
def purchases(request):
    if request.method == "GET":
        records = Purchase.objects.select_related("supplier").prefetch_related(
            "lines__item",
            "cashbook_entries",
        )
        return JsonResponse(
            {"results": [purchase_data(purchase) for purchase in records]},
        )

    data, error = read_json(request)
    if error:
        return error
    error = unknown_fields(data, PURCHASE_FIELDS)
    if error:
        return error
    supplier_id, error = parse_id(data.get("supplier_id"), "supplier_id")
    if error:
        return error
    try:
        supplier = Supplier.objects.get(pk=supplier_id, is_active=True)
    except Supplier.DoesNotExist:
        return JsonResponse({"detail": "Supplier not found or inactive."}, status=404)
    purchase_date, error = parse_transaction_date(
        data.get("purchase_date"),
        "purchase_date",
        timezone.localdate(),
    )
    if error:
        return error
    lines, error = prepare_purchase_lines(data.get("lines"))
    if error:
        return error

    purchase = Purchase(
        supplier=supplier,
        purchase_date=purchase_date,
        invoice_number=data.get("invoice_number", ""),
        notes=data.get("notes", ""),
        created_by=request.user,
    )
    try:
        purchase.full_clean()
    except ValidationError as validation_error:
        return validation_response(validation_error)

    with transaction.atomic():
        purchase.save()
        for line_data in lines:
            line = PurchaseLine(purchase=purchase, **line_data)
            line.full_clean()
            line.save()
            movement = StockMovement(
                item=line.item,
                purchase_line=line,
                movement_type=StockMovement.MovementType.RECEIPT,
                quantity=line.quantity,
                notes=f"Purchase {purchase.invoice_number or purchase.pk}",
                created_by=request.user,
            )
            movement.full_clean()
            movement.save()
    purchase = Purchase.objects.select_related("supplier").prefetch_related(
        "lines__item",
        "cashbook_entries",
    ).get(pk=purchase.pk)
    return JsonResponse(purchase_data(purchase), status=201)


@api_endpoint("GET")
def purchase_detail(request, pk):
    try:
        purchase = Purchase.objects.select_related("supplier").prefetch_related(
            "lines__item",
            "cashbook_entries",
        ).get(pk=pk)
    except Purchase.DoesNotExist:
        return JsonResponse({"detail": "Not found."}, status=404)
    return JsonResponse(purchase_data(purchase))


def expense_data(expense):
    return {
        "id": expense.pk,
        "expense_date": expense.expense_date.isoformat(),
        "category": expense.category,
        "department": expense.department,
        "amount": str(expense.amount),
        "supplier_id": expense.supplier_id,
        "reference": expense.reference,
        "description": expense.description,
        "total_paid": str(expense.total_paid),
        "amount_due": str(expense.amount_due),
        "payment_status": expense.payment_status,
        "currency": settings.CURRENCY_CODE,
        "created_by_id": expense.created_by_id,
        "created_at": expense.created_at.isoformat(),
    }


@api_endpoint("GET", "POST")
def expenses(request):
    if request.method == "GET":
        records = Expense.objects.select_related("supplier").prefetch_related(
            "cashbook_entries",
        )
        return JsonResponse({"results": [expense_data(expense) for expense in records]})

    data, error = read_json(request)
    if error:
        return error
    error = unknown_fields(data, EXPENSE_FIELDS)
    if error:
        return error
    expense_date, error = parse_transaction_date(
        data.get("expense_date"),
        "expense_date",
        timezone.localdate(),
    )
    if error:
        return error

    supplier = None
    if data.get("supplier_id") is not None:
        supplier_id, error = parse_id(data["supplier_id"], "supplier_id")
        if error:
            return error
        try:
            supplier = Supplier.objects.get(pk=supplier_id, is_active=True)
        except Supplier.DoesNotExist:
            return JsonResponse(
                {"detail": "Supplier not found or inactive."},
                status=404,
            )

    expense = Expense(
        expense_date=expense_date,
        category=data.get("category"),
        department=data.get("department", Expense.Department.GENERAL),
        amount=data.get("amount"),
        supplier=supplier,
        reference=data.get("reference", ""),
        description=data.get("description", ""),
        created_by=request.user,
    )
    try:
        expense.full_clean()
    except ValidationError as validation_error:
        return validation_response(validation_error)
    expense.save()
    return JsonResponse(expense_data(expense), status=201)


@api_endpoint("GET")
def expense_detail(request, pk):
    try:
        expense = Expense.objects.select_related("supplier").prefetch_related(
            "cashbook_entries",
        ).get(pk=pk)
    except Expense.DoesNotExist:
        return JsonResponse({"detail": "Not found."}, status=404)
    return JsonResponse(expense_data(expense))


def account_balance_expression():
    return Sum(
        Case(
            When(
                entries__entry_type__in=[
                    CashbookEntry.EntryType.OPENING,
                    CashbookEntry.EntryType.INFLOW,
                ],
                then=F("entries__amount"),
            ),
            When(
                entries__entry_type=CashbookEntry.EntryType.OUTFLOW,
                then=-F("entries__amount"),
            ),
            default=Decimal("0"),
            output_field=DecimalField(max_digits=16, decimal_places=2),
        )
    )


def account_data(account):
    return {
        "id": account.pk,
        "name": account.name,
        "account_type": account.account_type,
        "balance": str(account.balance or Decimal("0")),
        "currency": settings.CURRENCY_CODE,
        "is_active": account.is_active,
        "created_at": account.created_at.isoformat(),
    }


def cashbook_entry_data(entry):
    return {
        "id": entry.pk,
        "account_id": entry.account_id,
        "account_name": entry.account.name,
        "entry_type": entry.entry_type,
        "amount": str(entry.amount),
        "transaction_date": entry.transaction_date.isoformat(),
        "category": entry.category,
        "description": entry.description,
        "description_ur": entry.description_ur,
        "reference": entry.reference,
        "payment_method": entry.payment_method,
        "purchase_id": entry.purchase_id,
        "expense_id": entry.expense_id,
        "created_by_id": entry.created_by_id,
        "created_at": entry.created_at.isoformat(),
        "currency": settings.CURRENCY_CODE,
    }


@api_endpoint("GET", "POST")
def cashbook_accounts(request):
    permission_error = finance_manager_error(request)
    if permission_error:
        return permission_error
    if request.method == "GET":
        accounts = CashbookAccount.objects.annotate(
            balance=account_balance_expression(),
        )
        if request.GET.get("include_inactive") != "true":
            accounts = accounts.filter(is_active=True)
        return JsonResponse({"results": [account_data(account) for account in accounts]})

    data, error = read_json(request)
    if error:
        return error
    error = unknown_fields(data, {"name", "account_type", "opening_balance"})
    if error:
        return error
    account = CashbookAccount(
        name=data.get("name"),
        account_type=data.get(
            "account_type",
            CashbookAccount.AccountType.CASH,
        ),
    )
    try:
        account.full_clean()
    except ValidationError as validation_error:
        return validation_response(validation_error)

    opening_balance_field = CashbookEntry._meta.get_field("amount")
    opening_balance = data.get("opening_balance", "0")
    try:
        opening_balance = opening_balance_field.to_python(opening_balance)
    except (ValidationError, InvalidOperation, TypeError):
        return JsonResponse(
            {"errors": {"opening_balance": ["Enter a valid amount."]}},
            status=400,
        )
    if not opening_balance.is_finite() or opening_balance < 0:
        return JsonResponse(
            {"errors": {"opening_balance": ["Must not be negative."]}},
            status=400,
        )
    if opening_balance:
        try:
            opening_balance = opening_balance_field.clean(opening_balance, None)
        except ValidationError as validation_error:
            return validation_response(validation_error)

    with transaction.atomic():
        try:
            account.save()
        except IntegrityError:
            return JsonResponse(
                {"errors": {"name": ["An account with this name and type exists."]}},
                status=409,
            )
        if opening_balance:
            opening_entry = CashbookEntry(
                account=account,
                entry_type=CashbookEntry.EntryType.OPENING,
                amount=opening_balance,
                category="opening_balance",
                description="Opening balance",
                payment_method=CashbookEntry.PaymentMethod.CASH,
                created_by=request.user,
            )
            opening_entry.save()
    account.balance = opening_balance
    return JsonResponse(account_data(account), status=201)


@api_endpoint("GET", "PATCH", "DELETE")
def cashbook_account_detail(request, pk):
    permission_error = finance_manager_error(request)
    if permission_error:
        return permission_error
    try:
        account = CashbookAccount.objects.annotate(
            balance=account_balance_expression(),
        ).get(pk=pk)
    except CashbookAccount.DoesNotExist:
        return JsonResponse({"detail": "Not found."}, status=404)
    if request.method == "GET":
        return JsonResponse(account_data(account))
    if request.method == "DELETE":
        account.is_active = False
        account.save(update_fields=["is_active"])
        return JsonResponse({}, status=200)
    data, error = read_json(request)
    if error:
        return error
    error = unknown_fields(data, {"name", "is_active"})
    if error:
        return error
    error = apply_fields(account, data, {"name", "is_active"})
    if error:
        return error
    try:
        account.save()
    except IntegrityError:
        return JsonResponse(
            {"errors": {"name": ["An account with this name and type exists."]}},
            status=409,
        )
    return JsonResponse(account_data(account))


def payment_data(entry):
    response = cashbook_entry_data(entry)
    if entry.purchase_id:
        response["purchase"] = purchase_data(entry.purchase)
    elif entry.expense_id:
        response["expense"] = expense_data(entry.expense)
    return response


def create_payment(request, record_model, pk, record_type):
    permission_error = finance_manager_error(request)
    if permission_error:
        return permission_error
    data, error = read_json(request)
    if error:
        return error
    error = unknown_fields(data, PAYMENT_FIELDS)
    if error:
        return error
    account_id, error = parse_id(data.get("account_id"), "account_id")
    if error:
        return error
    transaction_date, error = parse_transaction_date(
        data.get("transaction_date"),
        "transaction_date",
        timezone.localdate(),
    )
    if error:
        return error

    with transaction.atomic():
        try:
            record = record_model.objects.select_for_update().get(pk=pk)
        except record_model.DoesNotExist:
            return JsonResponse({"detail": "Not found."}, status=404)
        try:
            account = CashbookAccount.objects.select_for_update().get(
                pk=account_id,
                is_active=True,
            )
        except CashbookAccount.DoesNotExist:
            return JsonResponse(
                {"detail": "Cashbook account not found or inactive."},
                status=404,
            )

        amount, error = clean_model_field(
            CashbookEntry,
            "amount",
            data.get("amount"),
        )
        if error:
            return error
        if amount > record.amount_due:
            return JsonResponse(
                {"errors": {"amount": ["Payment exceeds the outstanding balance."]}},
                status=409,
            )

        entry_kwargs = {
            "account": account,
            "entry_type": CashbookEntry.EntryType.OUTFLOW,
            "amount": amount,
            "transaction_date": transaction_date,
            "payment_method": data.get(
                "payment_method",
                CashbookEntry.PaymentMethod.CASH,
            ),
            "reference": data.get("reference", ""),
            "description": data.get("description", ""),
            "description_ur": data.get("description_ur", ""),
            "created_by": request.user,
        }
        if record_type == "purchase":
            entry_kwargs["category"] = "purchase_payment"
            entry_kwargs["purchase"] = record
        else:
            entry_kwargs["category"] = "expense_payment"
            entry_kwargs["expense"] = record
        entry = CashbookEntry(**entry_kwargs)
        try:
            entry.full_clean()
        except ValidationError as validation_error:
            return validation_response(validation_error)
        entry.save()
    entry = CashbookEntry.objects.select_related(
        "account",
        "purchase__supplier",
        "expense__supplier",
    ).prefetch_related(
        "purchase__lines__item",
        "purchase__cashbook_entries",
        "expense__cashbook_entries",
    ).get(pk=entry.pk)
    return JsonResponse(payment_data(entry), status=201)


@api_endpoint("POST")
def purchase_payments(request, pk):
    return create_payment(request, Purchase, pk, "purchase")


@api_endpoint("POST")
def expense_payments(request, pk):
    return create_payment(request, Expense, pk, "expense")


@api_endpoint("GET")
def cashbook_daily_summary(request):
    permission_error = finance_manager_error(request)
    if permission_error:
        return permission_error
    """Return opening balance, daily movement totals, and closing balance."""
    raw_date = request.GET.get("date")
    transaction_date, error = parse_transaction_date(
        raw_date,
        "date",
        timezone.localdate(),
    )
    if error:
        return error

    accounts = CashbookAccount.objects.filter(is_active=True).order_by("name")
    account_id = request.GET.get("account_id")
    if account_id:
        parsed_id, error = parse_id(account_id, "account_id")
        if error:
            return error
        accounts = accounts.filter(pk=parsed_id)

    results = []
    totals = {
        "opening_balance": Decimal("0"),
        "inflow": Decimal("0"),
        "outflow": Decimal("0"),
        "closing_balance": Decimal("0"),
    }
    from django.db.models import Q

    for account in accounts:
        entries = CashbookEntry.objects.filter(account=account)
        summary = entries.aggregate(
            opening=Sum(
                "amount",
                filter=(
                    Q(entry_type=CashbookEntry.EntryType.OPENING, transaction_date__lte=transaction_date)
                    | Q(entry_type=CashbookEntry.EntryType.INFLOW, transaction_date__lt=transaction_date)
                ),
            ),
            opening_out=Sum(
                "amount",
                filter=Q(entry_type=CashbookEntry.EntryType.OUTFLOW, transaction_date__lt=transaction_date),
            ),
            day_inflow=Sum(
                "amount",
                filter=Q(entry_type=CashbookEntry.EntryType.INFLOW, transaction_date=transaction_date),
            ),
            day_outflow=Sum(
                "amount",
                filter=Q(entry_type=CashbookEntry.EntryType.OUTFLOW, transaction_date=transaction_date),
            ),
        )
        opening = (summary["opening"] or Decimal("0")) - (summary["opening_out"] or Decimal("0"))
        inflow = summary["day_inflow"] or Decimal("0")
        outflow = summary["day_outflow"] or Decimal("0")
        closing = opening + inflow - outflow
        results.append({
            "account_id": account.pk,
            "account_name": account.name,
            "opening_balance": str(opening),
            "total_income": str(inflow),
            "total_expenses": str(outflow),
            "closing_balance": str(closing),
            "currency": settings.CURRENCY_CODE,
        })
        totals["opening_balance"] += opening
        totals["inflow"] += inflow
        totals["outflow"] += outflow
        totals["closing_balance"] += closing

    return JsonResponse({
        "date": transaction_date.isoformat(),
        "accounts": results,
        "totals": {
            "opening_balance": str(totals["opening_balance"]),
            "total_income": str(totals["inflow"]),
            "total_expenses": str(totals["outflow"]),
            "closing_balance": str(totals["closing_balance"]),
            "currency": settings.CURRENCY_CODE,
        },
    })


@api_endpoint("GET", "POST")
def cashbook_entries(request):
    permission_error = finance_manager_error(request)
    if permission_error:
        return permission_error
    if request.method == "GET":
        entries = CashbookEntry.objects.select_related(
            "account",
            "purchase",
            "expense",
        )
        account_id = request.GET.get("account_id")
        if account_id:
            parsed, error = parse_id(account_id, "account_id")
            if error:
                return error
            entries = entries.filter(account_id=parsed)
        for query_name, field_name in (
            ("from_date", "transaction_date__gte"),
            ("to_date", "transaction_date__lte"),
        ):
            if query_name in request.GET:
                parsed, error = parse_transaction_date(
                    request.GET[query_name],
                    query_name,
                )
                if error:
                    return error
                entries = entries.filter(**{field_name: parsed})
        entry_type = request.GET.get("entry_type")
        if entry_type:
            if entry_type not in CashbookEntry.EntryType.values:
                return JsonResponse({"errors": {"entry_type": ["Invalid entry type."]}}, status=400)
            entries = entries.filter(entry_type=entry_type)
        category = request.GET.get("category")
        if category:
            entries = entries.filter(category__iexact=category.strip())
        search = request.GET.get("search", "").strip()
        if search:
            from django.db.models import Q
            entries = entries.filter(
                Q(description__icontains=search)
                | Q(description_ur__icontains=search)
                | Q(reference__icontains=search)
                | Q(category__icontains=search)
                | Q(purchase__supplier__name_en__icontains=search)
                | Q(expense__supplier__name_en__icontains=search)
            )
        entries = entries.order_by("-transaction_date", "-id")
        try:
            page = int(request.GET.get("page", "1"))
            page_size = int(request.GET.get("page_size", "50"))
        except (TypeError, ValueError):
            return JsonResponse({"detail": "page and page_size must be integers."}, status=400)
        if page < 1 or not 1 <= page_size <= 200:
            return JsonResponse({"detail": "page must be positive and page_size must be between 1 and 200."}, status=400)
        total = entries.count()
        start = (page - 1) * page_size
        results = [cashbook_entry_data(entry) for entry in entries[start:start + page_size]]
        return JsonResponse({
            "results": results,
            "pagination": {
                "page": page,
                "page_size": page_size,
                "total": total,
                "pages": (total + page_size - 1) // page_size,
            },
        })

    data, error = read_json(request)
    if error:
        return error
    error = unknown_fields(
        data,
        {
            "account_id",
            "entry_type",
            "amount",
            "transaction_date",
            "category",
            "description",
            "description_ur",
            "reference",
            "payment_method",
        },
    )
    if error:
        return error
    if data.get("entry_type") not in {
        CashbookEntry.EntryType.OPENING,
        CashbookEntry.EntryType.INFLOW,
    }:
        return JsonResponse(
            {
                "errors": {
                    "entry_type": [
                        "Use a purchase or expense payment to record an outflow."
                    ]
                }
            },
            status=400,
        )
    account_id, error = parse_id(data.get("account_id"), "account_id")
    if error:
        return error
    transaction_date, error = parse_transaction_date(
        data.get("transaction_date"),
        "transaction_date",
        timezone.localdate(),
    )
    if error:
        return error

    with transaction.atomic():
        try:
            account = CashbookAccount.objects.select_for_update().get(
                pk=account_id,
                is_active=True,
            )
        except CashbookAccount.DoesNotExist:
            return JsonResponse(
                {"detail": "Cashbook account not found or inactive."},
                status=404,
            )
        entry = CashbookEntry(
            account=account,
            entry_type=data.get("entry_type"),
            amount=data.get("amount"),
            transaction_date=transaction_date,
            category=data.get("category", ""),
            description=data.get("description", ""),
            description_ur=data.get("description_ur", ""),
            reference=data.get("reference", ""),
            payment_method=data.get(
                "payment_method",
                CashbookEntry.PaymentMethod.CASH,
            ),
            created_by=request.user,
        )
        try:
            entry.full_clean()
        except ValidationError as validation_error:
            if (
                entry.entry_type == CashbookEntry.EntryType.OPENING
                and CashbookEntry.objects.filter(
                    account=account,
                    entry_type=CashbookEntry.EntryType.OPENING,
                ).exists()
            ):
                return JsonResponse(
                    {
                        "errors": {
                            "entry_type": [
                                "An opening balance is already recorded for this account."
                            ]
                        }
                    },
                    status=409,
                )
            return validation_response(validation_error)
        if entry.entry_type == CashbookEntry.EntryType.INFLOW and not entry.category:
            return JsonResponse(
                {"errors": {"category": ["This field is required for an inflow."]}},
                status=400,
            )
        entry.save()
    entry = CashbookEntry.objects.select_related("account").get(pk=entry.pk)
    return JsonResponse(cashbook_entry_data(entry), status=201)
