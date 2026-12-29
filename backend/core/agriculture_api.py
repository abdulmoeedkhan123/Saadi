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
    Crop,
    CropSeason,
    Expense,
    FarmField,
    FieldActivity,
    HarvestRecord,
    InventoryItem,
)
from core.operations_common import create_stock_issue


def optional_date(value, field_name):
    if value in (None, ""):
        return None, None
    return parse_transaction_date(value, field_name)


def field_data(field):
    return {
        "id": field.pk,
        "code": field.code,
        "name": field.name,
        "area": str(field.area),
        "area_unit": field.area_unit,
        "location": field.location,
        "is_active": field.is_active,
    }


@api_endpoint("GET", "POST")
def fields(request):
    if request.method == "GET":
        records = FarmField.objects.all()
        if request.GET.get("include_inactive") != "true":
            records = records.filter(is_active=True)
        return JsonResponse({"results": [field_data(field) for field in records]})

    data, error = read_json(request)
    if error:
        return error
    allowed = {"code", "name", "area", "area_unit", "location"}
    error = unknown_fields(data, allowed)
    if error:
        return error
    field = FarmField(
        code=data.get("code"),
        name=data.get("name"),
        area=data.get("area"),
        area_unit=data.get("area_unit", "acre"),
        location=data.get("location", ""),
    )
    try:
        field.full_clean()
    except ValidationError as validation_error:
        return validation_response(validation_error)
    field.save()
    return JsonResponse(field_data(field), status=201)


def crop_data(crop):
    return {
        "id": crop.pk,
        "name_en": crop.name_en,
        "name_ur": crop.name_ur,
        "is_active": crop.is_active,
    }


@api_endpoint("GET", "POST")
def crops(request):
    if request.method == "GET":
        records = Crop.objects.all()
        if request.GET.get("include_inactive") != "true":
            records = records.filter(is_active=True)
        return JsonResponse({"results": [crop_data(crop) for crop in records]})

    data, error = read_json(request)
    if error:
        return error
    error = unknown_fields(data, {"name_en", "name_ur"})
    if error:
        return error
    crop = Crop(
        name_en=data.get("name_en"),
        name_ur=data.get("name_ur", ""),
    )
    try:
        crop.full_clean()
    except ValidationError as validation_error:
        return validation_response(validation_error)
    crop.save()
    return JsonResponse(crop_data(crop), status=201)


def season_data(season):
    return {
        "id": season.pk,
        "field_id": season.field_id,
        "field_code": season.field.code,
        "crop_id": season.crop_id,
        "crop_name": season.crop.name_en,
        "season_name": season.season_name,
        "planted_area": str(season.planted_area),
        "area_unit": season.field.area_unit,
        "planting_date": (
            season.planting_date.isoformat() if season.planting_date else None
        ),
        "expected_harvest_date": (
            season.expected_harvest_date.isoformat()
            if season.expected_harvest_date
            else None
        ),
        "status": season.status,
        "notes": season.notes,
    }


@api_endpoint("GET", "POST")
def crop_seasons(request):
    if request.method == "GET":
        seasons = CropSeason.objects.select_related("field", "crop").all()
        return JsonResponse(
            {"results": [season_data(season) for season in seasons]},
        )

    data, error = read_json(request)
    if error:
        return error
    allowed = {
        "field_id",
        "crop_id",
        "season_name",
        "planted_area",
        "planting_date",
        "expected_harvest_date",
        "status",
        "notes",
    }
    error = unknown_fields(data, allowed)
    if error:
        return error
    field_id, error = parse_id(data.get("field_id"), "field_id")
    if error:
        return error
    crop_id, error = parse_id(data.get("crop_id"), "crop_id")
    if error:
        return error
    try:
        field = FarmField.objects.get(pk=field_id, is_active=True)
    except FarmField.DoesNotExist:
        return JsonResponse({"detail": "Field not found or inactive."}, status=404)
    try:
        crop = Crop.objects.get(pk=crop_id, is_active=True)
    except Crop.DoesNotExist:
        return JsonResponse({"detail": "Crop not found or inactive."}, status=404)
    planting_date, error = optional_date(data.get("planting_date"), "planting_date")
    if error:
        return error
    expected_harvest_date, error = optional_date(
        data.get("expected_harvest_date"),
        "expected_harvest_date",
    )
    if error:
        return error

    season = CropSeason(
        field=field,
        crop=crop,
        season_name=data.get("season_name"),
        planted_area=data.get("planted_area"),
        planting_date=planting_date,
        expected_harvest_date=expected_harvest_date,
        status=data.get("status", CropSeason.Status.PLANNED),
        notes=data.get("notes", ""),
        created_by=request.user,
    )
    try:
        season.full_clean()
    except ValidationError as validation_error:
        return validation_response(validation_error)
    season.save()
    return JsonResponse(season_data(season), status=201)


def activity_data(activity):
    return {
        "id": activity.pk,
        "season_id": activity.season_id,
        "activity_type": activity.activity_type,
        "activity_date": activity.activity_date.isoformat(),
        "inventory_item_id": activity.inventory_item_id,
        "quantity": str(activity.quantity) if activity.quantity is not None else None,
        "stock_movement_id": activity.stock_movement_id,
        "expense_id": activity.expense_id,
        "description": activity.description,
    }


@api_endpoint("GET", "POST")
def field_activities(request):
    if request.method == "GET":
        records = FieldActivity.objects.select_related(
            "season",
            "inventory_item",
            "stock_movement",
            "expense",
        )
        season_id = request.GET.get("season_id")
        if season_id:
            parsed, error = parse_id(season_id, "season_id")
            if error:
                return error
            records = records.filter(season_id=parsed)
        return JsonResponse(
            {"results": [activity_data(record) for record in records]},
        )

    data, error = read_json(request)
    if error:
        return error
    allowed = {
        "season_id",
        "activity_type",
        "activity_date",
        "inventory_item_id",
        "quantity",
        "expense_id",
        "description",
    }
    error = unknown_fields(data, allowed)
    if error:
        return error
    season_id, error = parse_id(data.get("season_id"), "season_id")
    if error:
        return error
    try:
        season = CropSeason.objects.select_related("field").get(
            pk=season_id,
            field__is_active=True,
        )
    except CropSeason.DoesNotExist:
        return JsonResponse({"detail": "Crop season not found."}, status=404)
    activity_date, error = parse_transaction_date(
        data.get("activity_date"),
        "activity_date",
        timezone.localdate(),
    )
    if error:
        return error

    item = None
    item_id = None
    quantity = None
    if data.get("inventory_item_id") is not None:
        item_id, error = parse_id(data["inventory_item_id"], "inventory_item_id")
        if error:
            return error
        try:
            item = InventoryItem.objects.get(pk=item_id, is_active=True)
        except InventoryItem.DoesNotExist:
            return JsonResponse(
                {"detail": "Inventory item not found or inactive."},
                status=404,
            )
        quantity, error = clean_model_field(
            FieldActivity,
            "quantity",
            data.get("quantity"),
        )
        if error:
            return error
    elif data.get("quantity") is not None:
        return JsonResponse(
            {"errors": {"quantity": ["An inventory item is required."]}},
            status=400,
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
    activity = FieldActivity(
        season=season,
        activity_type=data.get("activity_type"),
        activity_date=activity_date,
        inventory_item=item,
        quantity=quantity,
        expense=expense,
        description=data.get("description", ""),
        created_by=request.user,
    )
    try:
        activity.full_clean()
    except ValidationError as validation_error:
        return validation_response(validation_error)

    with transaction.atomic():
        if item_id is not None:
            movement, error = create_stock_issue(
                item_id,
                quantity,
                request.user,
                f"Field activity: {activity.get_activity_type_display()}",
            )
            if error:
                return error
            activity.stock_movement = movement
        activity.save()
        if activity.activity_type == FieldActivity.ActivityType.SOWING:
            CropSeason.objects.filter(
                pk=season.pk,
                status=CropSeason.Status.PLANNED,
            ).update(
                status=CropSeason.Status.PLANTED,
                planting_date=activity.activity_date,
            )
    return JsonResponse(activity_data(activity), status=201)


def harvest_data(harvest):
    return {
        "id": harvest.pk,
        "season_id": harvest.season_id,
        "harvest_date": harvest.harvest_date.isoformat(),
        "quantity_kg": str(harvest.quantity_kg),
        "grade": harvest.grade,
        "notes": harvest.notes,
    }


@api_endpoint("GET", "POST")
def harvests(request):
    if request.method == "GET":
        records = HarvestRecord.objects.select_related("season")
        season_id = request.GET.get("season_id")
        if season_id:
            parsed, error = parse_id(season_id, "season_id")
            if error:
                return error
            records = records.filter(season_id=parsed)
        return JsonResponse({"results": [harvest_data(record) for record in records]})

    data, error = read_json(request)
    if error:
        return error
    allowed = {"season_id", "harvest_date", "quantity_kg", "grade", "notes"}
    error = unknown_fields(data, allowed)
    if error:
        return error
    season_id, error = parse_id(data.get("season_id"), "season_id")
    if error:
        return error
    try:
        season = CropSeason.objects.get(pk=season_id)
    except CropSeason.DoesNotExist:
        return JsonResponse({"detail": "Crop season not found."}, status=404)
    harvest_date, error = parse_transaction_date(
        data.get("harvest_date"),
        "harvest_date",
        timezone.localdate(),
    )
    if error:
        return error
    harvest = HarvestRecord(
        season=season,
        harvest_date=harvest_date,
        quantity_kg=data.get("quantity_kg"),
        grade=data.get("grade", ""),
        notes=data.get("notes", ""),
        created_by=request.user,
    )
    try:
        harvest.full_clean()
    except ValidationError as validation_error:
        return validation_response(validation_error)
    with transaction.atomic():
        season = CropSeason.objects.select_for_update().get(pk=season.pk)
        harvest.season = season
        harvest.save()
        if season.status != CropSeason.Status.HARVESTED:
            season.status = CropSeason.Status.HARVESTED
            season.save(update_fields=["status"])
    return JsonResponse(harvest_data(harvest), status=201)
