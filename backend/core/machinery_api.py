from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone

from core.api import api_endpoint, read_json, validation_response
from core.finance_api import clean_model_field, parse_id, parse_transaction_date, unknown_fields
from core.models import (
    Expense,
    FieldActivity,
    InventoryItem,
    Machine,
    MachineFuelLog,
    MachineRepair,
    MachineUsage,
    Supplier,
)
from core.operations_common import create_stock_issue


def machine_data(machine):
    return {
        "id": machine.pk,
        "asset_code": machine.asset_code,
        "name": machine.name,
        "machine_type": machine.machine_type,
        "make_model": machine.make_model,
        "purchase_date": machine.purchase_date.isoformat() if machine.purchase_date else None,
        "is_active": machine.is_active,
        "notes": machine.notes,
    }


@api_endpoint("GET", "POST")
def machines(request):
    if request.method == "GET":
        records = Machine.objects.all()
        if request.GET.get("include_inactive") != "true":
            records = records.filter(is_active=True)
        return JsonResponse({"results": [machine_data(item) for item in records]})
    data, error = read_json(request)
    if error:
        return error
    error = unknown_fields(data, {"asset_code", "name", "machine_type", "make_model", "purchase_date", "notes"})
    if error:
        return error
    purchase_date = None
    if data.get("purchase_date"):
        purchase_date, error = parse_transaction_date(data["purchase_date"], "purchase_date")
        if error:
            return error
    machine = Machine(
        asset_code=data.get("asset_code"),
        name=data.get("name"),
        machine_type=data.get("machine_type"),
        make_model=data.get("make_model", ""),
        purchase_date=purchase_date,
        notes=data.get("notes", ""),
    )
    try:
        machine.full_clean()
    except ValidationError as exc:
        return validation_response(exc)
    machine.save()
    return JsonResponse(machine_data(machine), status=201)


def usage_data(record):
    return {
        "id": record.pk,
        "machine_id": record.machine_id,
        "machine_name": record.machine.name,
        "usage_date": record.usage_date.isoformat(),
        "hours": str(record.hours),
        "operator": record.operator,
        "activity": record.activity,
        "field_activity_id": record.field_activity_id,
        "notes": record.notes,
    }


@api_endpoint("GET", "POST")
def machine_usage(request):
    if request.method == "GET":
        records = MachineUsage.objects.select_related("machine", "field_activity")
        machine_id = request.GET.get("machine_id")
        if machine_id:
            parsed, error = parse_id(machine_id, "machine_id")
            if error:
                return error
            records = records.filter(machine_id=parsed)
        return JsonResponse({"results": [usage_data(item) for item in records[:500]]})
    data, error = read_json(request)
    if error:
        return error
    error = unknown_fields(data, {"machine_id", "usage_date", "hours", "operator", "activity", "field_activity_id", "notes"})
    if error:
        return error
    machine_id, error = parse_id(data.get("machine_id"), "machine_id")
    if error:
        return error
    try:
        machine = Machine.objects.get(pk=machine_id, is_active=True)
    except Machine.DoesNotExist:
        return JsonResponse({"detail": "Active machine not found."}, status=404)
    usage_date, error = parse_transaction_date(data.get("usage_date"), "usage_date", timezone.localdate())
    if error:
        return error
    field_activity = None
    if data.get("field_activity_id") not in (None, ""):
        activity_id, error = parse_id(data["field_activity_id"], "field_activity_id")
        if error:
            return error
        try:
            field_activity = FieldActivity.objects.get(pk=activity_id)
        except FieldActivity.DoesNotExist:
            return JsonResponse({"detail": "Field activity not found."}, status=404)
    record = MachineUsage(
        machine=machine, usage_date=usage_date, hours=data.get("hours"),
        operator=data.get("operator", ""), activity=data.get("activity", ""),
        field_activity=field_activity, notes=data.get("notes", ""),
        recorded_by=request.user,
    )
    try:
        record.full_clean()
    except ValidationError as exc:
        return validation_response(exc)
    record.save()
    return JsonResponse(usage_data(record), status=201)


def fuel_data(record):
    return {
        "id": record.pk,
        "machine_id": record.machine_id,
        "machine_name": record.machine.name,
        "inventory_item_id": record.inventory_item_id,
        "fuel_item": record.inventory_item.name_en,
        "fuel_date": record.fuel_date.isoformat(),
        "quantity": f"{record.quantity:.3f}",
        "stock_movement_id": record.stock_movement_id,
        "expense_id": record.expense_id,
        "notes": record.notes,
    }


@api_endpoint("GET", "POST")
def machine_fuel(request):
    if request.method == "GET":
        records = MachineFuelLog.objects.select_related("machine", "inventory_item", "stock_movement")
        return JsonResponse({"results": [fuel_data(item) for item in records[:500]]})
    data, error = read_json(request)
    if error:
        return error
    error = unknown_fields(data, {"machine_id", "inventory_item_id", "fuel_date", "quantity", "expense_id", "notes"})
    if error:
        return error
    machine_id, error = parse_id(data.get("machine_id"), "machine_id")
    if error:
        return error
    item_id, error = parse_id(data.get("inventory_item_id"), "inventory_item_id")
    if error:
        return error
    try:
        machine = Machine.objects.get(pk=machine_id, is_active=True)
        item = InventoryItem.objects.get(pk=item_id, is_active=True, category=InventoryItem.Category.DIESEL)
    except Machine.DoesNotExist:
        return JsonResponse({"detail": "Active machine not found."}, status=404)
    except InventoryItem.DoesNotExist:
        return JsonResponse({"detail": "Active diesel inventory item not found."}, status=404)
    fuel_date, error = parse_transaction_date(data.get("fuel_date"), "fuel_date", timezone.localdate())
    if error:
        return error
    expense = None
    if data.get("expense_id") not in (None, ""):
        expense_id, error = parse_id(data["expense_id"], "expense_id")
        if error:
            return error
        try:
            expense = Expense.objects.get(pk=expense_id)
        except Expense.DoesNotExist:
            return JsonResponse({"detail": "Expense not found."}, status=404)
    record = MachineFuelLog(
        machine=machine, inventory_item=item, fuel_date=fuel_date,
        quantity=data.get("quantity"), expense=expense, notes=data.get("notes", ""),
        recorded_by=request.user,
    )
    try:
        record.full_clean()
    except ValidationError as exc:
        return validation_response(exc)
    with transaction.atomic():
        movement, error = create_stock_issue(
            item.pk, record.quantity, request.user,
            f"Machine fuel: {machine.asset_code}",
            required_category=InventoryItem.Category.DIESEL,
        )
        if error:
            return error
        record.stock_movement = movement
        record.save()
    return JsonResponse(fuel_data(record), status=201)


def repair_data(record):
    return {
        "id": record.pk,
        "machine_id": record.machine_id,
        "machine_name": record.machine.name,
        "repair_date": record.repair_date.isoformat(),
        "description": record.description,
        "supplier_id": record.supplier_id,
        "expense_id": record.expense_id,
        "downtime_hours": str(record.downtime_hours),
        "notes": record.notes,
    }


@api_endpoint("GET", "POST")
def machine_repairs(request):
    if request.method == "GET":
        records = MachineRepair.objects.select_related("machine", "supplier", "expense")
        return JsonResponse({"results": [repair_data(item) for item in records[:500]]})
    data, error = read_json(request)
    if error:
        return error
    error = unknown_fields(data, {"machine_id", "repair_date", "description", "supplier_id", "expense_id", "downtime_hours", "notes"})
    if error:
        return error
    machine_id, error = parse_id(data.get("machine_id"), "machine_id")
    if error:
        return error
    try:
        machine = Machine.objects.get(pk=machine_id)
    except Machine.DoesNotExist:
        return JsonResponse({"detail": "Machine not found."}, status=404)
    repair_date, error = parse_transaction_date(data.get("repair_date"), "repair_date", timezone.localdate())
    if error:
        return error
    supplier = None
    if data.get("supplier_id") not in (None, ""):
        supplier_id, error = parse_id(data["supplier_id"], "supplier_id")
        if error:
            return error
        try:
            supplier = Supplier.objects.get(pk=supplier_id, is_active=True)
        except Supplier.DoesNotExist:
            return JsonResponse({"detail": "Supplier not found or inactive."}, status=404)
    expense = None
    if data.get("expense_id") not in (None, ""):
        expense_id, error = parse_id(data["expense_id"], "expense_id")
        if error:
            return error
        try:
            expense = Expense.objects.get(pk=expense_id)
        except Expense.DoesNotExist:
            return JsonResponse({"detail": "Expense not found."}, status=404)
    downtime_hours, error = clean_model_field(MachineRepair, "downtime_hours", data.get("downtime_hours", "0"))
    if error:
        return error
    record = MachineRepair(
        machine=machine, repair_date=repair_date, description=data.get("description"),
        supplier=supplier, expense=expense, downtime_hours=downtime_hours,
        notes=data.get("notes", ""), recorded_by=request.user,
    )
    try:
        record.full_clean()
    except ValidationError as exc:
        return validation_response(exc)
    record.save()
    return JsonResponse(repair_data(record), status=201)
