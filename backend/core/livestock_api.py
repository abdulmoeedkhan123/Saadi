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
    Animal,
    AnimalPurchase,
    AnimalWeight,
    FeedEvent,
    InventoryItem,
    Supplier,
)
from core.operations_common import create_stock_issue, record_linked_payment


def optional_date(value, field_name):
    if value in (None, ""):
        return None, None
    return parse_transaction_date(value, field_name)


def animal_data(animal):
    purchase = animal.purchase
    latest_weight = animal.weights.first()
    return {
        "id": animal.pk,
        "tag_number": animal.tag_number,
        "species": animal.species,
        "breed": animal.breed,
        "sex": animal.sex,
        "birth_date": animal.birth_date.isoformat() if animal.birth_date else None,
        "status": animal.status,
        "purchase_id": purchase.pk,
        "supplier_id": purchase.supplier_id,
        "purchase_date": purchase.purchase_date.isoformat(),
        "purchase_price": str(purchase.purchase_price),
        "total_paid": str(purchase.total_paid),
        "amount_due": str(purchase.amount_due),
        "payment_status": purchase.payment_status,
        "currency": settings.CURRENCY_CODE,
        "latest_weight_kg": (
            str(latest_weight.weight_kg) if latest_weight else None
        ),
        "notes": animal.notes,
    }


@api_endpoint("GET", "POST")
def animals(request):
    if request.method == "GET":
        records = Animal.objects.select_related("purchase__supplier").prefetch_related(
            "purchase__cashbook_entries",
            "weights",
        )
        if request.GET.get("include_inactive") != "true":
            records = records.filter(status=Animal.Status.ACTIVE)
        return JsonResponse({"results": [animal_data(animal) for animal in records]})

    data, error = read_json(request)
    if error:
        return error
    allowed = {
        "tag_number",
        "species",
        "breed",
        "sex",
        "birth_date",
        "supplier_id",
        "purchase_date",
        "purchase_price",
        "notes",
    }
    error = unknown_fields(data, allowed)
    if error:
        return error
    supplier_id, error = parse_id(data.get("supplier_id"), "supplier_id")
    if error:
        return error
    try:
        supplier = Supplier.objects.get(pk=supplier_id, is_active=True)
    except Supplier.DoesNotExist:
        return JsonResponse({"detail": "Supplier not found or inactive."}, status=404)
    birth_date, error = optional_date(data.get("birth_date"), "birth_date")
    if error:
        return error
    purchase_date, error = parse_transaction_date(
        data.get("purchase_date"),
        "purchase_date",
        timezone.localdate(),
    )
    if error:
        return error
    purchase_price, error = clean_model_field(
        AnimalPurchase,
        "purchase_price",
        data.get("purchase_price"),
    )
    if error:
        return error

    animal = Animal(
        tag_number=data.get("tag_number"),
        species=data.get("species"),
        breed=data.get("breed", ""),
        sex=data.get("sex", Animal.Sex.UNKNOWN),
        birth_date=birth_date,
        notes=data.get("notes", ""),
    )
    try:
        animal.full_clean()
    except ValidationError as validation_error:
        return validation_response(validation_error)

    with transaction.atomic():
        animal.save()
        purchase = AnimalPurchase(
            animal=animal,
            supplier=supplier,
            purchase_date=purchase_date,
            purchase_price=purchase_price,
            notes=data.get("notes", ""),
            created_by=request.user,
        )
        purchase.save()
    animal = Animal.objects.select_related("purchase__supplier").prefetch_related(
        "purchase__cashbook_entries",
        "weights",
    ).get(pk=animal.pk)
    return JsonResponse(animal_data(animal), status=201)


def weight_data(weight):
    return {
        "id": weight.pk,
        "animal_id": weight.animal_id,
        "recorded_date": weight.recorded_date.isoformat(),
        "weight_kg": str(weight.weight_kg),
        "notes": weight.notes,
        "recorded_by_id": weight.recorded_by_id,
    }


@api_endpoint("GET", "POST")
def animal_weights(request, pk):
    try:
        animal = Animal.objects.get(pk=pk, status=Animal.Status.ACTIVE)
    except Animal.DoesNotExist:
        return JsonResponse({"detail": "Active animal not found."}, status=404)
    if request.method == "GET":
        records = animal.weights.all()
        return JsonResponse({"results": [weight_data(weight) for weight in records]})

    data, error = read_json(request)
    if error:
        return error
    error = unknown_fields(data, {"recorded_date", "weight_kg", "notes"})
    if error:
        return error
    recorded_date, error = parse_transaction_date(
        data.get("recorded_date"),
        "recorded_date",
        timezone.localdate(),
    )
    if error:
        return error
    weight = AnimalWeight(
        animal=animal,
        recorded_date=recorded_date,
        weight_kg=data.get("weight_kg"),
        notes=data.get("notes", ""),
        recorded_by=request.user,
    )
    try:
        weight.full_clean()
    except ValidationError as validation_error:
        return validation_response(validation_error)
    weight.save()
    return JsonResponse(weight_data(weight), status=201)


def feed_event_data(event):
    return {
        "id": event.pk,
        "animal_id": event.animal_id,
        "feed_item_id": event.feed_item_id,
        "feed_item_name": event.feed_item.name_en,
        "feed_date": event.feed_date.isoformat(),
        "quantity": str(event.quantity),
        "stock_movement_id": event.stock_movement_id,
        "notes": event.notes,
    }


@api_endpoint("GET", "POST")
def feed_events(request):
    if request.method == "GET":
        records = FeedEvent.objects.select_related(
            "animal",
            "feed_item",
            "stock_movement",
        )
        animal_id = request.GET.get("animal_id")
        if animal_id:
            parsed, error = parse_id(animal_id, "animal_id")
            if error:
                return error
            records = records.filter(animal_id=parsed)
        return JsonResponse(
            {"results": [feed_event_data(event) for event in records]},
        )

    data, error = read_json(request)
    if error:
        return error
    error = unknown_fields(
        data,
        {"animal_id", "feed_item_id", "feed_date", "quantity", "notes"},
    )
    if error:
        return error
    animal_id, error = parse_id(data.get("animal_id"), "animal_id")
    if error:
        return error
    feed_item_id, error = parse_id(data.get("feed_item_id"), "feed_item_id")
    if error:
        return error
    try:
        animal = Animal.objects.get(pk=animal_id, status=Animal.Status.ACTIVE)
    except Animal.DoesNotExist:
        return JsonResponse({"detail": "Active animal not found."}, status=404)
    try:
        feed_item = InventoryItem.objects.get(
            pk=feed_item_id,
            category=InventoryItem.Category.FEED,
            is_active=True,
        )
    except InventoryItem.DoesNotExist:
        return JsonResponse(
            {"detail": "Active feed inventory item not found."},
            status=404,
        )
    feed_date, error = parse_transaction_date(
        data.get("feed_date"),
        "feed_date",
        timezone.localdate(),
    )
    if error:
        return error
    quantity, error = clean_model_field(
        FeedEvent,
        "quantity",
        data.get("quantity"),
    )
    if error:
        return error
    event = FeedEvent(
        animal=animal,
        feed_item=feed_item,
        feed_date=feed_date,
        quantity=quantity,
        notes=data.get("notes", ""),
        recorded_by=request.user,
    )
    try:
        event.full_clean()
    except ValidationError as validation_error:
        return validation_response(validation_error)

    with transaction.atomic():
        movement, error = create_stock_issue(
            feed_item.pk,
            quantity,
            request.user,
            f"Livestock feed for animal {animal.tag_number}",
            required_category=InventoryItem.Category.FEED,
        )
        if error:
            return error
        event.stock_movement = movement
        event.save()
    return JsonResponse(feed_event_data(event), status=201)


@api_endpoint("POST")
def animal_purchase_payments(request, pk):
    return record_linked_payment(
        request,
        AnimalPurchase,
        pk,
        "animal_purchase",
        "animal_purchase",
        "outflow",
        "Animal purchase not found.",
    )
