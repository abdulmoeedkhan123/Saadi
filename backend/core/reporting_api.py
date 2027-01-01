from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.db.models import Sum
from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_date

from core.api import api_endpoint
from core.models import (
    Animal,
    AnimalPurchase,
    CashbookAccount,
    CropSeason,
    Expense,
    FeedEvent,
    FieldActivity,
    HarvestRecord,
    InventoryItem,
    MeatProcessingBatch,
    MeatSale,
    Purchase,
    SilageBatch,
    SilageSale,
    StockMovement,
)


ZERO = Decimal("0")
MONEY_QUANTUM = Decimal("0.01")
OVERDUE_DAYS = 30


def money(value):
    return str((value or ZERO).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP))


def owner_permission_error(request):
    if request.user.is_superuser or request.user.groups.filter(name="Owner").exists():
        return None
    return JsonResponse({"detail": "Owner permission required."}, status=403)


def reporting_period(request):
    raw_start = request.GET.get("start_date")
    raw_end = request.GET.get("end_date")
    month = request.GET.get("month")
    year = request.GET.get("year")

    today = timezone.localdate()
    if raw_start or raw_end:
        if not raw_start or not raw_end:
            return None, JsonResponse(
                {"errors": {"date_range": ["start_date and end_date are required together."]}},
                status=400,
            )
        start_date = parse_date(raw_start)
        end_date = parse_date(raw_end)
        if start_date is None or end_date is None:
            return None, JsonResponse(
                {"errors": {"date_range": ["Dates must use YYYY-MM-DD format."]}},
                status=400,
            )
        preset = "custom"
    elif month:
        if len(month) != 7 or month[4] != "-":
            return None, JsonResponse(
                {"errors": {"month": ["Month must use YYYY-MM format."]}},
                status=400,
            )
        try:
            year_value = int(month[:4])
            month_value = int(month[5:])
            start_date = today.replace(year=year_value, month=month_value, day=1)
        except (TypeError, ValueError):
            return None, JsonResponse(
                {"errors": {"month": ["Month must use YYYY-MM format."]}},
                status=400,
            )
        if month_value == 12:
            end_date = today.replace(year=year_value + 1, month=1, day=1) - timedelta(days=1)
        else:
            end_date = today.replace(year=year_value, month=month_value + 1, day=1) - timedelta(days=1)
        preset = "month"
    elif year:
        try:
            year_value = int(year)
            if year_value < 1:
                raise ValueError
            start_date = today.replace(year=year_value, month=1, day=1)
            end_date = today.replace(year=year_value, month=12, day=31)
        except (TypeError, ValueError):
            return None, JsonResponse(
                {"errors": {"year": ["Year must be a positive four-digit integer."]}},
                status=400,
            )
        preset = "year"
    else:
        start_date = today.replace(day=1)
        if today.month == 12:
            end_date = today.replace(year=today.year + 1, month=1, day=1) - timedelta(days=1)
        else:
            end_date = today.replace(year=today.year, month=today.month + 1, day=1) - timedelta(days=1)
        preset = "current_month"

    if start_date > end_date:
        return None, JsonResponse(
            {"errors": {"date_range": ["start_date cannot be after end_date."]}},
            status=400,
        )

    return {
        "preset": preset,
        "start_date": start_date,
        "end_date": end_date,
        "cost_basis": "accrual",
        "currency": settings.CURRENCY_CODE,
    }, None


def period_payload(period):
    return {
        "preset": period["preset"],
        "start_date": period["start_date"].isoformat(),
        "end_date": period["end_date"].isoformat(),
        "cost_basis": period["cost_basis"],
        "currency": period["currency"],
    }


def inventory_unit_cost(item):
    movements = item.stock_movements.filter(
        movement_type__in=[
            StockMovement.MovementType.OPENING,
            StockMovement.MovementType.RECEIPT,
            StockMovement.MovementType.ADJUSTMENT_IN,
        ]
    ).select_related("purchase_line")
    quantity = ZERO
    value = ZERO
    for movement in movements:
        quantity += movement.quantity
        unit_cost = ZERO
        if movement.purchase_line_id:
            unit_cost = movement.purchase_line.unit_cost
        value += movement.quantity * unit_cost
    return (value / quantity).quantize(MONEY_QUANTUM) if quantity else ZERO


def item_stock(item):
    stock = item.stock_movements.aggregate(
        total=Sum("quantity")
    )["total"] or ZERO
    inbound_types = {
        StockMovement.MovementType.OPENING,
        StockMovement.MovementType.RECEIPT,
        StockMovement.MovementType.ADJUSTMENT_IN,
    }
    stock = ZERO
    for movement in item.stock_movements.all():
        if movement.movement_type in inbound_types:
            stock += movement.quantity
        else:
            stock -= movement.quantity
    return stock


def inventory_issue_cost(start_date, end_date):
    total = ZERO
    by_department = {name: ZERO for name, _label in Expense.Department.choices}
    issues = StockMovement.objects.filter(
        movement_type=StockMovement.MovementType.ISSUE,
        created_at__date__range=(start_date, end_date),
    ).select_related("item")
    cache = {}
    for issue in issues:
        if issue.item_id not in cache:
            cache[issue.item_id] = inventory_unit_cost(issue.item)
        cost = issue.quantity * cache[issue.item_id]
        total += cost
        activity = getattr(issue, "field_activity", None)
        if activity is not None:
            by_department["agriculture"] += cost
        elif hasattr(issue, "feed_event"):
            by_department["livestock"] += cost
        else:
            by_department["general"] += cost
    return total, by_department


def direct_expenses(start_date, end_date):
    expenses = Expense.objects.filter(expense_date__range=(start_date, end_date))
    by_department = {name: ZERO for name, _label in Expense.Department.choices}
    by_category = {}
    total = ZERO
    for expense in expenses:
        by_department[expense.department] += expense.amount
        by_category[expense.category] = by_category.get(expense.category, ZERO) + expense.amount
        total += expense.amount
    return total, by_department, by_category


def period_revenue(start_date, end_date):
    silage = ZERO
    silage_by_department = ZERO
    for sale in SilageSale.objects.filter(sale_date__range=(start_date, end_date)).prefetch_related("lines"):
        silage += sale.total
        silage_by_department += sale.total
    meat = ZERO
    meat_by_department = ZERO
    for sale in MeatSale.objects.filter(sale_date__range=(start_date, end_date)).prefetch_related("lines"):
        meat += sale.total
        meat_by_department += sale.total
    return silage + meat, {
        "silage": silage,
        "meat": meat,
        "livestock": ZERO,
        "agriculture": ZERO,
    }


@api_endpoint("GET")
def cost_allocation_rules(request):
    permission_error = owner_permission_error(request)
    if permission_error:
        return permission_error
    period, error = reporting_period(request)
    if error:
        return error
    return JsonResponse({
        "period": period_payload(period),
        "cost_basis": "accrual",
        "rules": {
            "revenue_recognition": "Sales are recognized on sale_date; receivables remain due until allocated payments.",
            "expense_recognition": "Expenses are recognized on expense_date and grouped by department.",
            "inventory_receipts": "Inventory purchases are balance-sheet acquisition costs and are not profit expense until issued.",
            "inventory_issues": "Issued inventory is valued with weighted-average receipt cost.",
            "direct_assets": "Animal purchases are direct livestock cost on purchase_date.",
            "general_overhead": "General, machinery, and unattributed expenses remain department costs.",
            "overdue_policy": f"Balances older than {OVERDUE_DAYS} days are overdue.",
        },
    })


@api_endpoint("GET")
def period_profit(request):
    permission_error = owner_permission_error(request)
    if permission_error:
        return permission_error
    period, error = reporting_period(request)
    if error:
        return error

    start = period["start_date"]
    end = period["end_date"]
    revenue, revenue_by_department = period_revenue(start, end)
    expense_total, expense_by_department, expense_by_category = direct_expenses(start, end)
    issue_total, issue_by_department = inventory_issue_cost(start, end)
    animal_cost = AnimalPurchase.objects.filter(purchase_date__range=(start, end)).aggregate(
        total=Sum("purchase_price")
    )["total"] or ZERO

    direct_by_department = dict(issue_by_department)
    direct_by_department["livestock"] = direct_by_department["livestock"] + animal_cost

    departments = {}
    total_cost = ZERO
    for name, _label in Expense.Department.choices:
        department_expense = expense_by_department[name]
        department_issue = direct_by_department[name]
        department_revenue = revenue_by_department.get(name, ZERO)
        department_cost = department_expense + department_issue
        department_profit = department_revenue - department_cost
        departments[name] = {
            "revenue": money(department_revenue),
            "expense": money(department_expense),
            "inventory_issue_cost": money(department_issue),
            "total_cost": money(department_cost),
            "profit": money(department_profit),
            "margin_percent": (
                str(((department_profit / department_revenue) * Decimal("100")).quantize(
                    Decimal("0.01")
                )) if department_revenue else "0.00"
            ),
        }
        total_cost += department_cost

    profit = revenue - total_cost
    return JsonResponse({
        "period": period_payload(period),
        "summary": {
            "revenue": money(revenue),
            "direct_expenses": money(expense_total),
            "inventory_issue_cost": money(issue_total),
            "animal_purchase_cost": money(animal_cost),
            "total_cost": money(total_cost),
            "profit": money(profit),
            "margin_percent": str(((profit / revenue) * Decimal("100")).quantize(Decimal("0.01"))) if revenue else "0.00",
        },
        "departments": departments,
        "expense_categories": {name: money(value) for name, value in sorted(expense_by_category.items())},
    })


@api_endpoint("GET")
def department_profit(request):
    return period_profit(request)


@api_endpoint("GET")
def position_summary(request):
    permission_error = owner_permission_error(request)
    if permission_error:
        return permission_error
    period, error = reporting_period(request)
    if error:
        return error
    as_of = period["end_date"]

    inventory_items = []
    inventory_value = ZERO
    low_stock = []
    for item in InventoryItem.objects.filter(is_active=True).prefetch_related("stock_movements"):
        stock = item_stock(item)
        unit_cost = inventory_unit_cost(item)
        value = stock * unit_cost
        inventory_value += value
        row = {
            "item_id": item.pk,
            "sku": item.sku,
            "name": item.name_en,
            "category": item.category,
            "unit": item.unit,
            "current_stock": str(stock),
            "reorder_level": str(item.reorder_level),
            "status": "low_stock" if stock <= item.reorder_level else "ok",
            "unit_cost": money(unit_cost),
            "inventory_value": money(value),
            "currency": settings.CURRENCY_CODE,
        }
        inventory_items.append(row)
        if stock <= item.reorder_level:
            low_stock.append(row)

    receivables = []
    receivable_total = ZERO
    cutoff = as_of - timedelta(days=OVERDUE_DAYS)
    for sale in SilageSale.objects.filter(sale_date__lte=as_of).prefetch_related("cashbook_entries"):
        due = sale.amount_due
        if due:
            receivable_total += due
            receivables.append({"source":"silage_sale", "id":sale.pk, "customer":sale.customer.name_en, "date":sale.sale_date.isoformat(), "amount_due":money(due), "overdue":sale.sale_date < cutoff})
    for sale in MeatSale.objects.filter(sale_date__lte=as_of).prefetch_related("cashbook_entries"):
        due = sale.amount_due
        if due:
            receivable_total += due
            receivables.append({"source":"meat_sale", "id":sale.pk, "customer":sale.customer.name_en, "date":sale.sale_date.isoformat(), "amount_due":money(due), "overdue":sale.sale_date < cutoff})

    payables = []
    payable_total = ZERO
    for purchase in Purchase.objects.filter(purchase_date__lte=as_of).prefetch_related("cashbook_entries"):
        due = purchase.amount_due
        if due:
            payable_total += due
            payables.append({"source":"purchase", "id":purchase.pk, "supplier":purchase.supplier.name_en, "date":purchase.purchase_date.isoformat(), "amount_due":money(due), "overdue":purchase.purchase_date < cutoff})
    for expense in Expense.objects.filter(expense_date__lte=as_of).prefetch_related("cashbook_entries"):
        due = expense.amount_due
        if due:
            payable_total += due
            payables.append({"source":"expense", "id":expense.pk, "supplier":expense.supplier.name_en if expense.supplier else None, "date":expense.expense_date.isoformat(), "amount_due":money(due), "overdue":expense.expense_date < cutoff})
    for purchase in AnimalPurchase.objects.filter(purchase_date__lte=as_of).prefetch_related("cashbook_entries"):
        due = purchase.amount_due
        if due:
            payable_total += due
            payables.append({"source":"animal_purchase", "id":purchase.pk, "supplier":purchase.supplier.name_en, "date":purchase.purchase_date.isoformat(), "amount_due":money(due), "overdue":purchase.purchase_date < cutoff})

    accounts = []
    cash_total = ZERO
    for account in CashbookAccount.objects.filter(is_active=True).prefetch_related("entries"):
        balance = ZERO
        for entry in account.entries.all():
            if entry.transaction_date > as_of:
                continue
            if entry.entry_type in {"opening", "inflow"}:
                balance += entry.amount
            elif entry.entry_type == "outflow":
                balance -= entry.amount
        cash_total += balance
        accounts.append({"account_id":account.pk, "name":account.name, "balance":money(balance), "currency":settings.CURRENCY_CODE})

    return JsonResponse({
        "period": period_payload(period),
        "inventory": {"items":inventory_items, "low_stock_count":len(low_stock), "total_value":money(inventory_value), "currency":settings.CURRENCY_CODE},
        "receivables": {"items":receivables, "total":money(receivable_total), "overdue_total":money(sum((Decimal(row["amount_due"]) for row in receivables if row["overdue"]), ZERO)), "currency":settings.CURRENCY_CODE},
        "payables": {"items":payables, "total":money(payable_total), "overdue_total":money(sum((Decimal(row["amount_due"]) for row in payables if row["overdue"]), ZERO)), "currency":settings.CURRENCY_CODE},
        "cash": {"accounts":accounts, "total":money(cash_total), "currency":settings.CURRENCY_CODE},
    })


@api_endpoint("GET")
def unit_economics(request):
    permission_error = owner_permission_error(request)
    if permission_error:
        return permission_error

    crop_rows = []
    for season in CropSeason.objects.select_related("field", "crop"):
        harvested = HarvestRecord.objects.filter(season=season).aggregate(total=Sum("quantity_kg"))["total"] or ZERO
        activities = FieldActivity.objects.filter(season=season).select_related("expense", "stock_movement")
        cost = ZERO
        for activity in activities:
            if activity.expense_id:
                cost += activity.expense.amount
            if activity.stock_movement_id:
                movement = activity.stock_movement
                cost += movement.quantity * inventory_unit_cost(movement.item)
        area = season.planted_area
        crop_rows.append({
            "season_id":season.pk,
            "season_name":season.season_name,
            "crop":season.crop.name_en,
            "planted_area":str(area),
            "area_unit":season.field.area_unit,
            "harvest_kg":str(harvested),
            "yield_per_area":str((harvested / area).quantize(Decimal("0.001"))) if area else "0.000",
            "cost":money(cost),
            "cost_per_area":money(cost / area if area else ZERO),
        })

    silage_rows = []
    for batch in SilageBatch.objects.prefetch_related("sale_lines", "expense"):
        cost = batch.expense.amount if batch.expense_id else ZERO
        revenue = ZERO
        for line in batch.sale_lines.all():
            revenue += line.line_total
        profit = revenue - cost
        silage_rows.append({
            "batch_id":batch.pk,
            "batch_code":batch.batch_code,
            "bale_count":batch.bale_count,
            "bales_available":batch.bales_available,
            "cost":money(cost),
            "revenue":money(revenue),
            "profit":money(profit),
            "profit_per_bale":money(profit / batch.bale_count if batch.bale_count else ZERO),
        })

    livestock_rows = []
    for animal in Animal.objects.select_related("purchase__supplier").prefetch_related("weights", "feed_events__stock_movement"):
        if not hasattr(animal, "purchase"):
            continue
        purchase_cost = animal.purchase.purchase_price
        feed_cost = ZERO
        latest_weight = ZERO
        weight_gain = ZERO
        weights = list(animal.weights.all())
        if weights:
            latest_weight = weights[0].weight_kg
            oldest_weight = weights[-1].weight_kg
            weight_gain = max(latest_weight - oldest_weight, ZERO)
        for feed in animal.feed_events.all():
            feed_cost += feed.quantity * inventory_unit_cost(feed.feed_item)
        total_cost = purchase_cost + feed_cost
        livestock_rows.append({
            "animal_id":animal.pk,
            "tag_number":animal.tag_number,
            "purchase_cost":money(purchase_cost),
            "feed_cost":money(feed_cost),
            "total_cost":money(total_cost),
            "latest_weight_kg":str(latest_weight),
            "weight_gain_kg":str(weight_gain),
            "cost_per_kg":money(total_cost / latest_weight if latest_weight else ZERO),
        })

    return JsonResponse({
        "currency":settings.CURRENCY_CODE,
        "crop_seasons":crop_rows,
        "silage_batches":silage_rows,
        "livestock":livestock_rows,
    })


@api_endpoint("GET")
def alerts(request):
    permission_error = owner_permission_error(request)
    if permission_error:
        return permission_error
    period, error = reporting_period(request)
    if error:
        return error

    today = timezone.localdate()
    cutoff = today - timedelta(days=OVERDUE_DAYS)
    alerts_list = []

    for item in InventoryItem.objects.filter(is_active=True).prefetch_related("stock_movements"):
        stock = item_stock(item)
        if stock <= item.reorder_level:
            alerts_list.append({"type":"low_stock", "severity":"warning", "code":f"item:{item.pk}", "message":f"{item.name_en} stock is {stock} {item.unit}; reorder level is {item.reorder_level}.", "item_id":item.pk})

    for sale in SilageSale.objects.filter(sale_date__lt=cutoff).prefetch_related("cashbook_entries"):
        due = sale.amount_due
        if due:
            alerts_list.append({"type":"overdue_receivable", "severity":"warning", "code":f"silage_sale:{sale.pk}", "message":f"Silage sale {sale.pk} has {money(due)} overdue.", "amount":money(due)})
    for sale in MeatSale.objects.filter(sale_date__lt=cutoff).prefetch_related("cashbook_entries"):
        due = sale.amount_due
        if due:
            alerts_list.append({"type":"overdue_receivable", "severity":"warning", "code":f"meat_sale:{sale.pk}", "message":f"Meat sale {sale.pk} has {money(due)} overdue.", "amount":money(due)})

    for purchase in Purchase.objects.filter(purchase_date__lt=cutoff).prefetch_related("cashbook_entries"):
        due = purchase.amount_due
        if due:
            alerts_list.append({"type":"overdue_payable", "severity":"warning", "code":f"purchase:{purchase.pk}", "message":f"Purchase {purchase.pk} has {money(due)} unpaid.", "amount":money(due)})
    for expense in Expense.objects.filter(expense_date__lt=cutoff).prefetch_related("cashbook_entries"):
        due = expense.amount_due
        if due:
            alerts_list.append({"type":"overdue_payable", "severity":"warning", "code":f"expense:{expense.pk}", "message":f"Expense {expense.pk} has {money(due)} unpaid.", "amount":money(due)})

    for batch in SilageBatch.objects.prefetch_related("sale_lines", "expense"):
        cost = batch.expense.amount if batch.expense_id else ZERO
        revenue = sum((line.line_total for line in batch.sale_lines.all()), ZERO)
        if revenue and revenue < cost:
            alerts_list.append({"type":"negative_margin", "severity":"critical", "code":f"silage_batch:{batch.pk}", "message":f"Silage batch {batch.batch_code} has negative margin.", "cost":money(cost), "revenue":money(revenue)})

    expense_rows = list(Expense.objects.filter(expense_date__range=(period["start_date"], period["end_date"])))
    if expense_rows:
        average = sum((row.amount for row in expense_rows), ZERO) / len(expense_rows)
        threshold = average * Decimal("2")
        for expense in expense_rows:
            if expense.amount > threshold:
                alerts_list.append({"type":"unusual_cost", "severity":"warning", "code":f"expense:{expense.pk}", "message":f"Expense {expense.pk} is above twice the period average.", "amount":money(expense.amount), "threshold":money(threshold)})

    return JsonResponse({
        "period": period_payload(period),
        "count": len(alerts_list),
        "overdue_days": OVERDUE_DAYS,
        "alerts": alerts_list,
    })


@api_endpoint("GET")
def owner_dashboard(request):
    permission_error = owner_permission_error(request)
    if permission_error:
        return permission_error
    profit_request = request
    profit_response = period_profit(profit_request)
    position_response = position_summary(profit_request)
    alerts_response = alerts(profit_request)

    if profit_response.status_code != 200:
        return profit_response
    if position_response.status_code != 200:
        return position_response
    if alerts_response.status_code != 200:
        return alerts_response

    import json
    return JsonResponse({
        "period_profit": json.loads(profit_response.content),
        "position": json.loads(position_response.content),
        "alerts": json.loads(alerts_response.content),
    })
