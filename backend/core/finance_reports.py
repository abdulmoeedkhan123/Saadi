"""Consolidated customer, supplier and cashbook reporting endpoints.

Balances are derived from the existing sales, purchase, expense and cashbook
ledgers. This module deliberately does not create shadow accounting balances.
"""
import csv
import io
from decimal import Decimal

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.db.models import Sum
from django.utils import timezone
from django.utils.dateparse import parse_date

from core.api import api_endpoint
from core.models import (
    AnimalPurchase,
    CashbookEntry,
    Expense,
    MeatSale,
    Purchase,
    SilageSale,
)
from core.finance_api import finance_manager_error, parse_transaction_date


ZERO = Decimal("0.00")
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe(value):
    text = "" if value is None else str(value)
    if text.startswith(_CSV_FORMULA_PREFIXES):
        return f"'{text}"
    return text


def _date_range(request):
    start = end = None
    if request.GET.get("from_date"):
        start, error = parse_transaction_date(request.GET["from_date"], "from_date")
        if error:
            return None, None, error
    if request.GET.get("to_date"):
        end, error = parse_transaction_date(request.GET["to_date"], "to_date")
        if error:
            return None, None, error
    if start and end and start > end:
        return None, None, JsonResponse(
            {"errors": {"date_range": ["from_date must not be after to_date."]}},
            status=400,
        )
    return start, end, None


def _apply_dates(queryset, field, start, end):
    if start:
        queryset = queryset.filter(**{f"{field}__gte": start})
    if end:
        queryset = queryset.filter(**{f"{field}__lte": end})
    return queryset


def _money(value):
    return str(value or ZERO)


def _customer_sale_rows(start, end, customer_id=None):
    rows = []
    for kind, model in (("silage", SilageSale), ("meat", MeatSale)):
        sales = model.objects.select_related("customer").prefetch_related(
            "lines", "cashbook_entries"
        )
        sales = _apply_dates(sales, "sale_date", start, end)
        if customer_id:
            sales = sales.filter(customer_id=customer_id)
        for sale in sales:
            rows.append({
                "sale_type": kind,
                "sale_id": sale.pk,
                "customer_id": sale.customer_id,
                "customer": sale.customer.name_en,
                "customer_ur": sale.customer.name_ur,
                "date": sale.sale_date.isoformat(),
                "total": sale.total,
                "paid": sale.total_paid,
                "balance": sale.amount_due,
                "status": sale.payment_status,
                "notes": sale.notes,
            })
    return rows


@api_endpoint("GET")
def customer_receivables(request):
    denied = finance_manager_error(request)
    if denied:
        return denied
    start, end, error = _date_range(request)
    if error:
        return error
    customer_id = request.GET.get("customer_id")
    if customer_id:
        try:
            customer_id = int(customer_id)
            if customer_id < 1:
                raise ValueError
        except (TypeError, ValueError):
            return JsonResponse({"errors": {"customer_id": ["Use a positive integer."]}}, status=400)
    rows = _customer_sale_rows(start, end, customer_id)
    outstanding = sum((row["balance"] for row in rows), ZERO)
    total = sum((row["total"] for row in rows), ZERO)
    paid = sum((row["paid"] for row in rows), ZERO)
    results = [{
        **row,
        "total": _money(row["total"]),
        "paid": _money(row["paid"]),
        "balance": _money(row["balance"]),
    } for row in rows]
    return JsonResponse({
        "results": results,
        "totals": {
            "invoiced": _money(total),
            "received": _money(paid),
            "outstanding": _money(outstanding),
            "currency": settings.CURRENCY_CODE,
        },
    })


@api_endpoint("GET")
def supplier_ledger(request):
    denied = finance_manager_error(request)
    if denied:
        return denied
    start, end, error = _date_range(request)
    if error:
        return error
    supplier_id = request.GET.get("supplier_id")
    if supplier_id:
        try:
            supplier_id = int(supplier_id)
            if supplier_id < 1:
                raise ValueError
        except (TypeError, ValueError):
            return JsonResponse({"errors": {"supplier_id": ["Use a positive integer."]}}, status=400)

    rows = []
    purchases = Purchase.objects.select_related("supplier").prefetch_related("lines", "cashbook_entries")
    purchases = _apply_dates(purchases, "purchase_date", start, end)
    expenses = Expense.objects.select_related("supplier").prefetch_related("cashbook_entries").filter(supplier__isnull=False)
    expenses = _apply_dates(expenses, "expense_date", start, end)
    animal_purchases = AnimalPurchase.objects.select_related("supplier", "animal").prefetch_related("cashbook_entries")
    animal_purchases = _apply_dates(animal_purchases, "purchase_date", start, end)
    if supplier_id:
        purchases = purchases.filter(supplier_id=supplier_id)
        expenses = expenses.filter(supplier_id=supplier_id)
        animal_purchases = animal_purchases.filter(supplier_id=supplier_id)

    for purchase in purchases:
        rows.append(("purchase", purchase.pk, purchase.supplier, purchase.purchase_date, purchase.total, purchase.total_paid, purchase.invoice_number))
    for expense in expenses:
        rows.append(("expense", expense.pk, expense.supplier, expense.expense_date, expense.amount, expense.total_paid, expense.reference))
    for purchase in animal_purchases:
        rows.append(("animal_purchase", purchase.pk, purchase.supplier, purchase.purchase_date, purchase.purchase_price, purchase.total_paid, purchase.animal.tag_number))

    rows.sort(key=lambda item: (item[3], item[0], item[1]), reverse=True)
    results = []
    total = paid = due = ZERO
    for kind, record_id, supplier, record_date, amount, amount_paid, reference in rows:
        balance = max(amount - amount_paid, ZERO)
        total += amount
        paid += amount_paid
        due += balance
        results.append({
            "source_type": kind,
            "source_id": record_id,
            "supplier_id": supplier.pk,
            "supplier": supplier.name_en,
            "supplier_ur": supplier.name_ur,
            "date": record_date.isoformat(),
            "reference": reference or "",
            "total": _money(amount),
            "paid": _money(amount_paid),
            "balance": _money(balance),
            "status": "paid" if balance == 0 else ("part_paid" if amount_paid else "unpaid"),
        })
    return JsonResponse({
        "results": results,
        "totals": {
            "invoiced": _money(total),
            "paid": _money(paid),
            "outstanding": _money(due),
            "currency": settings.CURRENCY_CODE,
        },
    })


@api_endpoint("GET")
def financial_report(request):
    denied = finance_manager_error(request)
    if denied:
        return denied
    start, end, error = _date_range(request)
    if error:
        return error

    entries = CashbookEntry.objects.all()
    entries = _apply_dates(entries, "transaction_date", start, end)
    account_id = request.GET.get("account_id")
    if account_id:
        try:
            account_id = int(account_id)
            if account_id < 1:
                raise ValueError
        except (TypeError, ValueError):
            return JsonResponse({"errors": {"account_id": ["Use a positive integer."]}}, status=400)
        entries = entries.filter(account_id=account_id)

    inflow = entries.filter(entry_type=CashbookEntry.EntryType.INFLOW).aggregate(value=Sum("amount"))["value"] or ZERO
    outflow = entries.filter(entry_type=CashbookEntry.EntryType.OUTFLOW).aggregate(value=Sum("amount"))["value"] or ZERO
    receivables = _customer_sale_rows(start, end)
    receivable_due = sum((row["balance"] for row in receivables), ZERO)

    supplier_items = []
    for model, date_field, amount_field in (
        (Purchase, "purchase_date", None),
        (Expense, "expense_date", "amount"),
        (AnimalPurchase, "purchase_date", "purchase_price"),
    ):
        records = model.objects.prefetch_related("cashbook_entries")
        records = _apply_dates(records, date_field, start, end)
        if model is Purchase:
            records = records.prefetch_related("lines")
        for record in records:
            amount = getattr(record, amount_field) if amount_field else record.total
            supplier_items.append(max(amount - record.total_paid, ZERO))
    payable_due = sum(supplier_items, ZERO)

    data = {
        "from_date": start.isoformat() if start else None,
        "to_date": end.isoformat() if end else None,
        "income_received": _money(inflow),
        "expenses_paid": _money(outflow),
        "net_cash_movement": _money(inflow - outflow),
        "customer_receivables": _money(receivable_due),
        "supplier_payables": _money(payable_due),
        "currency": settings.CURRENCY_CODE,
        "basis": "Cash movements use cashbook dates; outstanding balances use source-record dates in the selected range.",
    }
    if request.GET.get("format") == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="agri360-financial-report.csv"'
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(["Metric", "Amount", "Currency"])
        for key in ("income_received", "expenses_paid", "net_cash_movement", "customer_receivables", "supplier_payables"):
            writer.writerow([key, data[key], _csv_safe(settings.CURRENCY_CODE)])
        return response
    return JsonResponse(data)



@api_endpoint("GET")
def cashbook_csv_export(request):
    denied = finance_manager_error(request)
    if denied:
        return denied
    start, end, error = _date_range(request)
    if error:
        return error
    entries = CashbookEntry.objects.select_related("account").all()
    entries = _apply_dates(entries, "transaction_date", start, end)
    account_id = request.GET.get("account_id")
    if account_id:
        try:
            account_id = int(account_id)
            if account_id < 1:
                raise ValueError
        except (TypeError, ValueError):
            return JsonResponse({"errors": {"account_id": ["Use a positive integer."]}}, status=400)
        entries = entries.filter(account_id=account_id)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="agri360-roznamcha.csv"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow([
        "transaction_date", "account", "entry_type", "amount", "category",
        "description_en", "description_ur", "reference",
    ])
    for entry in entries.order_by("transaction_date", "id"):
        writer.writerow([
            entry.transaction_date.isoformat(),
            _csv_safe(entry.account.name),
            entry.entry_type,
            entry.amount,
            _csv_safe(entry.category),
            _csv_safe(entry.description),
            _csv_safe(entry.description_ur),
            _csv_safe(entry.reference),
        ])
    return response


@api_endpoint("POST")
def cashbook_csv_import_preview(request):
    denied = finance_manager_error(request)
    if denied:
        return denied
    upload = request.FILES.get("file")
    if upload is None:
        return JsonResponse({"errors": {"file": ["Upload a CSV file."]}}, status=400)
    if upload.size > 5 * 1024 * 1024:
        return JsonResponse({"errors": {"file": ["Maximum CSV size is 5 MB."]}}, status=400)
    try:
        text = upload.read().decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
    except (UnicodeDecodeError, csv.Error):
        return JsonResponse({"errors": {"file": ["CSV must be UTF-8 encoded."]}}, status=400)
    required = {
        "transaction_date", "account", "entry_type", "amount", "category",
        "description_en", "description_ur", "reference",
    }
    if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
        return JsonResponse({
            "errors": {"columns": [f"Required columns: {', '.join(sorted(required))}."]}
        }, status=400)

    from core.models import CashbookAccount
    accounts = {account.name: account for account in CashbookAccount.objects.filter(is_active=True)}
    seen = set()
    results = []
    errors = []
    for line_number, raw in enumerate(reader, start=2):
        row_errors = []
        value = lambda key: (raw.get(key) or "").strip()
        date_value = value("transaction_date")
        parsed_date = parse_date(date_value) if date_value else None
        if parsed_date is None:
            row_errors.append("transaction_date must use YYYY-MM-DD.")
        account = accounts.get(value("account"))
        if account is None:
            row_errors.append("Unknown or inactive cashbook account.")
        entry_type = value("entry_type")
        if entry_type not in {CashbookEntry.EntryType.INFLOW, CashbookEntry.EntryType.OPENING}:
            row_errors.append("Only inflow and opening rows can be imported; outflows must use linked payments.")
        try:
            amount = Decimal((raw.get("amount") or "").strip())
            if not amount.is_finite() or amount <= 0:
                raise ValueError
        except Exception:
            amount = None
            row_errors.append("amount must be a positive decimal.")
        if entry_type == CashbookEntry.EntryType.INFLOW and not value("category"):
            row_errors.append("category is required for inflows.")
        normalized_amount = amount.quantize(Decimal("0.01")) if amount is not None else None
        fingerprint = (
            date_value, account.pk if account else None, entry_type,
            str(normalized_amount) if normalized_amount is not None else "", value("reference"),
        )
        if fingerprint in seen:
            row_errors.append("Duplicate row within this file.")
        seen.add(fingerprint)
        if account and parsed_date and amount is not None and entry_type in CashbookEntry.EntryType.values:
            if CashbookEntry.objects.filter(
                account=account, transaction_date=parsed_date,
                entry_type=entry_type, amount=amount,
                reference=value("reference"),
            ).exists():
                row_errors.append("A matching ledger row already exists.")
        item = {
            "line": line_number,
            "transaction_date": date_value,
            "account": value("account"),
            "entry_type": entry_type,
            "amount": str(amount) if amount is not None else None,
            "category": value("category"),
            "description_en": value("description_en"),
            "description_ur": value("description_ur"),
            "reference": value("reference"),
            "valid": not row_errors,
            "errors": row_errors,
        }
        results.append(item)
        if row_errors:
            errors.append({"line": line_number, "errors": row_errors})
    return JsonResponse({
        "status": "preview_only",
        "posted": False,
        "total_rows": len(results),
        "valid_rows": sum(1 for item in results if item["valid"]),
        "invalid_rows": len(errors),
        "results": results,
        "errors": errors,
        "message": "Preview only. No financial records have been created.",
    })
