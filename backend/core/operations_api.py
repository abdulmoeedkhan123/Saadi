from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum
from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_date

from core.api import api_endpoint, item_stock_expression
from core.models import (
    Animal,
    CropSeason,
    FarmField,
    HarvestRecord,
    InventoryItem,
    Machine,
    MeatProcessingBatch,
    SilageBatch,
)


@api_endpoint("GET")
def operations_summary(request):
    today = timezone.localdate()
    fields = FarmField.objects.filter(is_active=True)
    seasons = CropSeason.objects.all()
    harvests = HarvestRecord.objects.all()
    batches = SilageBatch.objects.all()
    animals = Animal.objects.filter(status=Animal.Status.ACTIVE)
    meat_batches = MeatProcessingBatch.objects.all()
    machines = Machine.objects.filter(is_active=True)

    from_date = request.GET.get("from_date")
    to_date = request.GET.get("to_date")
    if from_date and parse_date(from_date) is None:
        return JsonResponse({"errors": {"from_date": ["Enter a valid ISO date."]}}, status=400)
    if to_date and parse_date(to_date) is None:
        return JsonResponse({"errors": {"to_date": ["Enter a valid ISO date."]}}, status=400)
    if from_date and to_date and from_date > to_date:
        return JsonResponse({"errors": {"date_range": ["from_date cannot be after to_date."]}}, status=400)
    if from_date:
        harvests = harvests.filter(harvest_date__gte=from_date)
        batches = batches.filter(production_date__gte=from_date)
        meat_batches = meat_batches.filter(processing_date__gte=from_date)
    if to_date:
        harvests = harvests.filter(harvest_date__lte=to_date)
        batches = batches.filter(production_date__lte=to_date)
        meat_batches = meat_batches.filter(processing_date__lte=to_date)

    stock_items = InventoryItem.objects.filter(is_active=True).annotate(
        current_stock=item_stock_expression(),
    )
    low_stock = [
        {
            "id": item.pk,
            "sku": item.sku,
            "name_en": item.name_en,
            "current_stock": str(item.current_stock or Decimal("0")),
            "reorder_level": str(item.reorder_level),
            "unit": item.unit,
        }
        for item in stock_items
        if (item.current_stock or Decimal("0")) <= item.reorder_level
    ][:100]

    harvest_total = harvests.aggregate(total=Sum("quantity_kg"))["total"] or Decimal("0")
    silage_available = sum(
        (batch.bales_available for batch in batches.prefetch_related("sale_lines")),
        0,
    )
    meat_available = sum(
        (batch.meat_available_kg for batch in meat_batches.prefetch_related("sale_lines")),
        Decimal("0"),
    )
    upcoming = list(
        CropSeason.objects.filter(
            expected_harvest_date__gte=today,
            expected_harvest_date__lte=today + timedelta(days=30),
        ).select_related("field", "crop").values(
            "id", "season_name", "expected_harvest_date",
            "field__code", "crop__name_en",
        )[:100]
    )
    for item in upcoming:
        item["expected_harvest_date"] = item["expected_harvest_date"].isoformat()

    return JsonResponse({
        "as_of": today.isoformat(),
        "counts": {
            "active_fields": fields.count(),
            "crop_seasons": seasons.count(),
            "silage_batches": batches.count(),
            "active_animals": animals.count(),
            "inventory_items": stock_items.count(),
            "active_machines": machines.count(),
            "meat_processing_batches": meat_batches.count(),
        },
        "production": {
            "harvest_quantity_kg": str(harvest_total),
            "available_silage_bales": silage_available,
            "available_meat_kg": str(meat_available),
        },
        "low_stock_items": low_stock,
        "upcoming_harvests_30_days": upcoming,
    })
