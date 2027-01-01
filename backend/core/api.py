import json
from decimal import Decimal
from functools import wraps

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Case, DecimalField, F, Sum, When
from django.http import JsonResponse

from core.models import Customer, InventoryItem, StockMovement, Supplier


CONTACT_FIELDS = {
    "name_en",
    "name_ur",
    "phone",
    "email",
    "address_en",
    "address_ur",
    "notes",
    "is_active",
}
ITEM_FIELDS = {
    "sku",
    "name_en",
    "name_ur",
    "category",
    "unit",
    "reorder_level",
    "is_active",
}


def api_endpoint(*methods):
    def decorate(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return JsonResponse(
                    {"detail": "Authentication required."},
                    status=401,
                )
            if request.method not in methods:
                response = JsonResponse(
                    {"detail": "Method not allowed."},
                    status=405,
                )
                response["Allow"] = ", ".join(methods)
                return response
            return view(request, *args, **kwargs)

        return wrapped

    return decorate


def read_json(request):
    content_type = (request.content_type or "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        return None, JsonResponse(
            {"detail": "Content-Type must be application/json."},
            status=415,
        )
    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None, JsonResponse({"detail": "Invalid JSON."}, status=400)
    if not isinstance(data, dict):
        return None, JsonResponse(
            {"detail": "The JSON body must be an object."},
            status=400,
        )
    return data, None


def validation_response(error):
    if hasattr(error, "message_dict"):
        errors = error.message_dict
    else:
        errors = {"non_field_errors": error.messages}
    return JsonResponse({"errors": errors}, status=400)


def apply_fields(instance, data, allowed_fields):
    unknown_fields = sorted(set(data) - allowed_fields)
    if unknown_fields:
        return JsonResponse(
            {"errors": {"unknown_fields": unknown_fields}},
            status=400,
        )
    for field, value in data.items():
        setattr(instance, field, value)
    try:
        instance.full_clean()
    except ValidationError as error:
        return validation_response(error)
    return None


def contact_data(contact):
    return {
        "id": contact.pk,
        "name_en": contact.name_en,
        "name_ur": contact.name_ur,
        "phone": contact.phone,
        "email": contact.email,
        "address_en": contact.address_en,
        "address_ur": contact.address_ur,
        "notes": contact.notes,
        "is_active": contact.is_active,
        "created_at": contact.created_at.isoformat(),
        "updated_at": contact.updated_at.isoformat(),
    }


def contact_collection(request, model):
    if request.method == "GET":
        include_inactive = request.GET.get("include_inactive") == "true"
        records = model.objects.all()
        if not include_inactive:
            records = records.filter(is_active=True)
        return JsonResponse(
            {"results": [contact_data(record) for record in records]},
        )

    data, error = read_json(request)
    if error:
        return error
    contact = model()
    error = apply_fields(contact, data, CONTACT_FIELDS)
    if error:
        return error
    contact.save()
    return JsonResponse(contact_data(contact), status=201)


def contact_detail(request, model, pk):
    try:
        contact = model.objects.get(pk=pk)
    except model.DoesNotExist:
        return JsonResponse({"detail": "Not found."}, status=404)
    if request.method == "GET":
        return JsonResponse(contact_data(contact))
    if request.method == "DELETE":
        contact.is_active = False
        contact.save(update_fields=["is_active", "updated_at"])
        return JsonResponse({}, status=200)

    data, error = read_json(request)
    if error:
        return error
    error = apply_fields(contact, data, CONTACT_FIELDS)
    if error:
        return error
    contact.save()
    return JsonResponse(contact_data(contact))


@api_endpoint("GET", "POST")
def suppliers(request):
    return contact_collection(request, Supplier)


@api_endpoint("GET", "PATCH", "DELETE")
def supplier_detail(request, pk):
    return contact_detail(request, Supplier, pk)


@api_endpoint("GET", "POST")
def customers(request):
    return contact_collection(request, Customer)


@api_endpoint("GET", "PATCH", "DELETE")
def customer_detail(request, pk):
    return contact_detail(request, Customer, pk)


def item_stock_expression():
    return Sum(
        Case(
            When(
                stock_movements__movement_type__in=[
                    StockMovement.MovementType.OPENING,
                    StockMovement.MovementType.RECEIPT,
                    StockMovement.MovementType.ADJUSTMENT_IN,
                ],
                then=F("stock_movements__quantity"),
            ),
            When(
                stock_movements__movement_type__in=[
                    StockMovement.MovementType.ISSUE,
                    StockMovement.MovementType.ADJUSTMENT_OUT,
                ],
                then=-F("stock_movements__quantity"),
            ),
            default=Decimal("0"),
            output_field=DecimalField(max_digits=14, decimal_places=3),
        )
    )


def item_data(item):
    return {
        "id": item.pk,
        "sku": item.sku,
        "name_en": item.name_en,
        "name_ur": item.name_ur,
        "category": item.category,
        "unit": item.unit,
        "reorder_level": str(item.reorder_level),
        "current_stock": str(item.current_stock or Decimal("0")),
        "is_active": item.is_active,
        "created_at": item.created_at.isoformat(),
        "updated_at": item.updated_at.isoformat(),
    }


def sku_conflict(sku, exclude_pk=None):
    if not isinstance(sku, str):
        return False
    matching_items = InventoryItem.objects.filter(sku=sku)
    if exclude_pk is not None:
        matching_items = matching_items.exclude(pk=exclude_pk)
    return matching_items.exists()


def inventory_item_collection(request):
    if request.method == "GET":
        items = InventoryItem.objects.annotate(current_stock=item_stock_expression())
        if request.GET.get("include_inactive") != "true":
            items = items.filter(is_active=True)
        return JsonResponse({"results": [item_data(item) for item in items]})

    data, error = read_json(request)
    if error:
        return error
    if sku_conflict(data.get("sku")):
        return JsonResponse(
            {"errors": {"sku": ["An item with this SKU already exists."]}},
            status=409,
        )
    item = InventoryItem()
    error = apply_fields(item, data, ITEM_FIELDS)
    if error:
        return error
    try:
        item.save()
    except IntegrityError:
        return JsonResponse(
            {"errors": {"sku": ["An item with this SKU already exists."]}},
            status=409,
        )
    item.current_stock = Decimal("0")
    return JsonResponse(item_data(item), status=201)


def inventory_item_detail(request, pk):
    try:
        item = InventoryItem.objects.annotate(
            current_stock=item_stock_expression()
        ).get(pk=pk)
    except InventoryItem.DoesNotExist:
        return JsonResponse({"detail": "Not found."}, status=404)
    if request.method == "GET":
        return JsonResponse(item_data(item))
    if request.method == "DELETE":
        item.is_active = False
        item.save(update_fields=["is_active", "updated_at"])
        return JsonResponse({}, status=200)

    data, error = read_json(request)
    if error:
        return error
    if "sku" in data and sku_conflict(data["sku"], exclude_pk=item.pk):
        return JsonResponse(
            {"errors": {"sku": ["An item with this SKU already exists."]}},
            status=409,
        )
    error = apply_fields(item, data, ITEM_FIELDS)
    if error:
        return error
    try:
        item.save()
    except IntegrityError:
        return JsonResponse(
            {"errors": {"sku": ["An item with this SKU already exists."]}},
            status=409,
        )
    return JsonResponse(item_data(item))


@api_endpoint("GET", "POST")
def inventory_items(request):
    return inventory_item_collection(request)


@api_endpoint("GET", "PATCH", "DELETE")
def inventory_item_detail_view(request, pk):
    return inventory_item_detail(request, pk)


def movement_data(movement):
    return {
        "id": movement.pk,
        "item_id": movement.item_id,
        "purchase_line_id": movement.purchase_line_id,
        "movement_type": movement.movement_type,
        "quantity": str(movement.quantity),
        "notes": movement.notes,
        "created_by_id": movement.created_by_id,
        "created_at": movement.created_at.isoformat(),
    }


@api_endpoint("GET", "POST")
def stock_movements(request):
    if request.method == "GET":
        movements = StockMovement.objects.select_related("item", "created_by")
        item_id = request.GET.get("item_id")
        if item_id:
            if not item_id.isdecimal():
                return JsonResponse(
                    {"errors": {"item_id": ["Must be a positive integer."]}},
                    status=400,
                )
            movements = movements.filter(item_id=int(item_id))
        return JsonResponse(
            {"results": [movement_data(movement) for movement in movements]},
        )

    data, error = read_json(request)
    if error:
        return error
    allowed_fields = {"item_id", "movement_type", "quantity", "notes"}
    unknown_fields = sorted(set(data) - allowed_fields)
    if unknown_fields:
        return JsonResponse(
            {"errors": {"unknown_fields": unknown_fields}},
            status=400,
        )
    if data.get("movement_type") == StockMovement.MovementType.RECEIPT:
        return JsonResponse(
            {
                "errors": {
                    "movement_type": [
                        "Record stock receipts through the purchase register."
                    ]
                }
            },
            status=400,
        )
    try:
        item_id = int(data["item_id"])
    except (KeyError, TypeError, ValueError):
        return JsonResponse(
            {"errors": {"item_id": ["A valid item_id is required."]}},
            status=400,
        )

    with transaction.atomic():
        try:
            item = InventoryItem.objects.select_for_update().get(pk=item_id)
        except InventoryItem.DoesNotExist:
            return JsonResponse({"detail": "Inventory item not found."}, status=404)
        movement = StockMovement(
            item=item,
            movement_type=data.get("movement_type"),
            quantity=data.get("quantity"),
            notes=data.get("notes", ""),
            created_by=request.user,
        )
        error = apply_fields(
            movement,
            {
                "movement_type": movement.movement_type,
                "quantity": movement.quantity,
                "notes": movement.notes,
            },
            {"movement_type", "quantity", "notes"},
        )
        if error:
            return error
        balance = (
            StockMovement.objects.filter(item=item)
            .aggregate(
                balance=Sum(
                    Case(
                        When(
                            movement_type__in=[
                                StockMovement.MovementType.OPENING,
                                StockMovement.MovementType.RECEIPT,
                                StockMovement.MovementType.ADJUSTMENT_IN,
                            ],
                            then=F("quantity"),
                        ),
                        When(
                            movement_type__in=[
                                StockMovement.MovementType.ISSUE,
                                StockMovement.MovementType.ADJUSTMENT_OUT,
                            ],
                            then=-F("quantity"),
                        ),
                        default=Decimal("0"),
                        output_field=DecimalField(
                            max_digits=14,
                            decimal_places=3,
                        ),
                    )
                )
            )["balance"]
            or Decimal("0")
        )
        if movement.movement_type in {
            StockMovement.MovementType.ISSUE,
            StockMovement.MovementType.ADJUSTMENT_OUT,
        } and movement.quantity > balance:
            return JsonResponse(
                {
                    "errors": {
                        "quantity": [
                            f"Insufficient stock; current balance is {balance}."
                        ]
                    }
                },
                status=409,
            )
        try:
            with transaction.atomic():
                movement.save()
        except IntegrityError:
            return JsonResponse(
                {
                    "errors": {
                        "movement_type": [
                            "An opening movement has already been recorded for this item."
                        ]
                    }
                },
                status=409,
            )
    return JsonResponse(movement_data(movement), status=201)
