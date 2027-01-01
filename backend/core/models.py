from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


class BusinessContact(models.Model):
    name_en = models.CharField(max_length=200)
    name_ur = models.CharField(max_length=200, blank=True)
    phone = models.CharField(max_length=32, blank=True)
    email = models.EmailField(blank=True)
    address_en = models.TextField(blank=True)
    address_ur = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        ordering = ["name_en", "id"]

    def __str__(self):
        return self.name_en


class Supplier(BusinessContact):
    pass


class Customer(BusinessContact):
    pass


class InventoryItem(models.Model):
    class Category(models.TextChoices):
        FERTILIZER = "fertilizer", "Fertilizer"
        PESTICIDE = "pesticide", "Pesticide"
        DIESEL = "diesel", "Diesel"
        FEED = "feed", "Feed"
        SEED = "seed", "Seed"
        VETERINARY = "veterinary", "Veterinary"
        OTHER = "other", "Other"

    sku = models.CharField(max_length=64, unique=True)
    name_en = models.CharField(max_length=200)
    name_ur = models.CharField(max_length=200, blank=True)
    category = models.CharField(max_length=20, choices=Category.choices)
    unit = models.CharField(max_length=20)
    reorder_level = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        default=0,
        validators=[MinValueValidator(0)],
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name_en", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(reorder_level__gte=0),
                name="inventory_reorder_level_nonnegative",
            ),
        ]

    def __str__(self):
        return f"{self.sku} - {self.name_en}"


class CashbookAccount(models.Model):
    class AccountType(models.TextChoices):
        CASH = "cash", "Cash"

    name = models.CharField(max_length=120)
    account_type = models.CharField(
        max_length=8,
        choices=AccountType.choices,
        default=AccountType.CASH,
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["account_type", "name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["account_type", "name"],
                name="unique_cashbook_account_name_per_type",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.account_type})"


class Purchase(models.Model):
    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        related_name="purchases",
    )
    purchase_date = models.DateField(default=timezone.localdate)
    invoice_number = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="purchases",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-purchase_date", "-id"]

    @property
    def total(self):
        return sum(
            (line.line_total for line in self.lines.all()),
            Decimal("0"),
        )

    @property
    def total_paid(self):
        return sum(
            (entry.amount for entry in self.cashbook_entries.all()),
            Decimal("0"),
        )

    @property
    def amount_due(self):
        return max(self.total - self.total_paid, Decimal("0"))

    @property
    def payment_status(self):
        if self.amount_due == 0:
            return "paid"
        if self.total_paid:
            return "part_paid"
        return "unpaid"

    def __str__(self):
        return f"Purchase {self.pk} - {self.supplier}"


class PurchaseLine(models.Model):
    purchase = models.ForeignKey(
        Purchase,
        on_delete=models.PROTECT,
        related_name="lines",
    )
    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.PROTECT,
        related_name="purchase_lines",
    )
    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    unit_cost = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0"))],
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="purchase_line_quantity_positive",
            ),
            models.CheckConstraint(
                condition=Q(unit_cost__gte=0),
                name="purchase_line_cost_nonnegative",
            ),
        ]

    @property
    def line_total(self):
        return (self.quantity * self.unit_cost).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )


class Expense(models.Model):
    class Category(models.TextChoices):
        LABOR = "labor", "Labor"
        FUEL = "fuel", "Fuel"
        MAINTENANCE = "maintenance", "Maintenance"
        UTILITIES = "utilities", "Utilities"
        TRANSPORT = "transport", "Transport"
        ADMIN = "admin", "Administration"
        VETERINARY = "veterinary", "Veterinary"
        OTHER = "other", "Other"

    class Department(models.TextChoices):
        GENERAL = "general", "General"
        AGRICULTURE = "agriculture", "Agriculture"
        SILAGE = "silage", "Silage"
        LIVESTOCK = "livestock", "Livestock"
        MEAT = "meat", "Meat"
        MACHINERY = "machinery", "Machinery"

    expense_date = models.DateField(default=timezone.localdate)
    category = models.CharField(max_length=20, choices=Category.choices)
    department = models.CharField(
        max_length=20,
        choices=Department.choices,
        default=Department.GENERAL,
    )
    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="expenses",
    )
    reference = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="expenses",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-expense_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="expense_amount_positive",
            ),
        ]

    @property
    def total_paid(self):
        return sum(
            (entry.amount for entry in self.cashbook_entries.all()),
            Decimal("0"),
        )

    @property
    def amount_due(self):
        return max(self.amount - self.total_paid, Decimal("0"))

    @property
    def payment_status(self):
        if self.amount_due == 0:
            return "paid"
        if self.total_paid:
            return "part_paid"
        return "unpaid"


class FarmField(models.Model):
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=120)
    area = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    area_unit = models.CharField(max_length=20, default="acre")
    location = models.CharField(max_length=200, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(area__gt=0),
                name="farm_field_area_positive",
            ),
        ]

    def __str__(self):
        return f"{self.code} - {self.name}"


class Crop(models.Model):
    name_en = models.CharField(max_length=120, unique=True)
    name_ur = models.CharField(max_length=120, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name_en", "id"]

    def __str__(self):
        return self.name_en


class CropSeason(models.Model):
    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        PLANTED = "planted", "Planted"
        HARVESTED = "harvested", "Harvested"

    field = models.ForeignKey(
        FarmField,
        on_delete=models.PROTECT,
        related_name="crop_seasons",
    )
    crop = models.ForeignKey(
        Crop,
        on_delete=models.PROTECT,
        related_name="seasons",
    )
    season_name = models.CharField(max_length=80)
    planted_area = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    planting_date = models.DateField(null=True, blank=True)
    expected_harvest_date = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.PLANNED,
    )
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="crop_seasons",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-planting_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(planted_area__gt=0),
                name="crop_season_planted_area_positive",
            ),
        ]

    def clean(self):
        super().clean()
        if self.field_id and self.planted_area and self.planted_area > self.field.area:
            raise ValidationError(
                {"planted_area": "Planted area cannot exceed the field area."}
            )


class FieldActivity(models.Model):
    class ActivityType(models.TextChoices):
        LAND_PREPARATION = "land_preparation", "Land preparation"
        SOWING = "sowing", "Sowing"
        IRRIGATION = "irrigation", "Irrigation"
        FERTILIZER = "fertilizer", "Fertilizer"
        PEST_CONTROL = "pest_control", "Pest control"
        WEEDING = "weeding", "Weeding"
        OTHER = "other", "Other"

    season = models.ForeignKey(
        CropSeason,
        on_delete=models.PROTECT,
        related_name="activities",
    )
    activity_type = models.CharField(max_length=24, choices=ActivityType.choices)
    activity_date = models.DateField(default=timezone.localdate)
    inventory_item = models.ForeignKey(
        InventoryItem,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="field_activities",
    )
    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    stock_movement = models.OneToOneField(
        "StockMovement",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="field_activity",
    )
    expense = models.ForeignKey(
        Expense,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="field_activities",
    )
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="field_activities",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-activity_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(inventory_item__isnull=True, quantity__isnull=True)
                    | Q(inventory_item__isnull=False, quantity__gt=0)
                ),
                name="field_activity_stock_fields_consistent",
            ),
        ]

    def clean(self):
        super().clean()
        if bool(self.inventory_item_id) != (self.quantity is not None):
            raise ValidationError(
                "An inventory item and its quantity must be supplied together."
            )


class HarvestRecord(models.Model):
    season = models.ForeignKey(
        CropSeason,
        on_delete=models.PROTECT,
        related_name="harvests",
    )
    harvest_date = models.DateField(default=timezone.localdate)
    quantity_kg = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    grade = models.CharField(max_length=40, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="harvest_records",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-harvest_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity_kg__gt=0),
                name="harvest_quantity_positive",
            ),
        ]


class SilageBatch(models.Model):
    batch_code = models.CharField(max_length=64, unique=True)
    production_date = models.DateField(default=timezone.localdate)
    source_season = models.ForeignKey(
        CropSeason,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="silage_batches",
    )
    input_weight_kg = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    bale_count = models.PositiveIntegerField()
    bale_weight_kg = models.DecimalField(
        max_digits=10,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    expense = models.ForeignKey(
        Expense,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="silage_batches",
    )
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="silage_batches",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-production_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(input_weight_kg__gt=0),
                name="silage_input_weight_positive",
            ),
            models.CheckConstraint(
                condition=Q(bale_count__gt=0),
                name="silage_bale_count_positive",
            ),
            models.CheckConstraint(
                condition=Q(bale_weight_kg__gt=0),
                name="silage_bale_weight_positive",
            ),
        ]

    @property
    def total_baled_weight_kg(self):
        return self.bale_count * self.bale_weight_kg

    @property
    def bales_sold(self):
        return sum(line.bale_count for line in self.sale_lines.all())

    @property
    def bales_available(self):
        return self.bale_count - self.bales_sold


class SaleBase(models.Model):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="%(class)s_sales",
    )
    sale_date = models.DateField(default=timezone.localdate)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="%(class)s_sales",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True
        ordering = ["-sale_date", "-id"]

    @property
    def total(self):
        return sum(
            (line.line_total for line in self.lines.all()),
            Decimal("0"),
        )

    @property
    def total_paid(self):
        return sum(
            (entry.amount for entry in self.cashbook_entries.all()),
            Decimal("0"),
        )

    @property
    def amount_due(self):
        return max(self.total - self.total_paid, Decimal("0"))

    @property
    def payment_status(self):
        if self.amount_due == 0:
            return "paid"
        if self.total_paid:
            return "part_paid"
        return "unpaid"


class SilageSale(SaleBase):
    pass


class SilageSaleLine(models.Model):
    sale = models.ForeignKey(
        SilageSale,
        on_delete=models.PROTECT,
        related_name="lines",
    )
    batch = models.ForeignKey(
        SilageBatch,
        on_delete=models.PROTECT,
        related_name="sale_lines",
    )
    bale_count = models.PositiveIntegerField()
    unit_price = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(bale_count__gt=0),
                name="silage_sale_bale_count_positive",
            ),
            models.CheckConstraint(
                condition=Q(unit_price__gt=0),
                name="silage_sale_price_positive",
            ),
        ]

    @property
    def line_total(self):
        return self.unit_price * self.bale_count


class Animal(models.Model):
    class Species(models.TextChoices):
        CATTLE = "cattle", "Cattle"
        BUFFALO = "buffalo", "Buffalo"
        GOAT = "goat", "Goat"
        SHEEP = "sheep", "Sheep"
        OTHER = "other", "Other"

    class Sex(models.TextChoices):
        FEMALE = "female", "Female"
        MALE = "male", "Male"
        UNKNOWN = "unknown", "Unknown"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        SOLD = "sold", "Sold"
        PROCESSED = "processed", "Processed"
        DECEASED = "deceased", "Deceased"

    tag_number = models.CharField(max_length=64, unique=True)
    species = models.CharField(max_length=16, choices=Species.choices)
    breed = models.CharField(max_length=100, blank=True)
    sex = models.CharField(
        max_length=8,
        choices=Sex.choices,
        default=Sex.UNKNOWN,
    )
    birth_date = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["tag_number", "id"]

    def __str__(self):
        return self.tag_number


class AnimalPurchase(models.Model):
    animal = models.OneToOneField(
        Animal,
        on_delete=models.PROTECT,
        related_name="purchase",
    )
    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        related_name="animal_purchases",
    )
    purchase_date = models.DateField(default=timezone.localdate)
    purchase_price = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="animal_purchases",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-purchase_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(purchase_price__gt=0),
                name="animal_purchase_price_positive",
            ),
        ]

    @property
    def total_paid(self):
        return sum(
            (entry.amount for entry in self.cashbook_entries.all()),
            Decimal("0"),
        )

    @property
    def amount_due(self):
        return max(self.purchase_price - self.total_paid, Decimal("0"))

    @property
    def payment_status(self):
        if self.amount_due == 0:
            return "paid"
        if self.total_paid:
            return "part_paid"
        return "unpaid"


class AnimalWeight(models.Model):
    animal = models.ForeignKey(
        Animal,
        on_delete=models.PROTECT,
        related_name="weights",
    )
    recorded_date = models.DateField(default=timezone.localdate)
    weight_kg = models.DecimalField(
        max_digits=10,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="animal_weights",
    )

    class Meta:
        ordering = ["-recorded_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(weight_kg__gt=0),
                name="animal_weight_positive",
            ),
        ]


class FeedEvent(models.Model):
    animal = models.ForeignKey(
        Animal,
        on_delete=models.PROTECT,
        related_name="feed_events",
    )
    feed_item = models.ForeignKey(
        InventoryItem,
        on_delete=models.PROTECT,
        related_name="feed_events",
    )
    feed_date = models.DateField(default=timezone.localdate)
    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    stock_movement = models.OneToOneField(
        "StockMovement",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="feed_event",
    )
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="feed_events",
    )

    class Meta:
        ordering = ["-feed_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="feed_event_quantity_positive",
            ),
        ]


class MeatProcessingBatch(models.Model):
    batch_code = models.CharField(max_length=64, unique=True)
    animal = models.OneToOneField(
        Animal,
        on_delete=models.PROTECT,
        related_name="meat_processing",
    )
    processing_date = models.DateField(default=timezone.localdate)
    live_weight_kg = models.DecimalField(max_digits=10, decimal_places=3)
    carcass_weight_kg = models.DecimalField(max_digits=10, decimal_places=3)
    meat_output_kg = models.DecimalField(max_digits=10, decimal_places=3)
    byproduct_weight_kg = models.DecimalField(
        max_digits=10,
        decimal_places=3,
        default=0,
    )
    expense = models.ForeignKey(
        Expense,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="meat_processing_batches",
    )
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="meat_processing_batches",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-processing_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(live_weight_kg__gt=0),
                name="meat_live_weight_positive",
            ),
            models.CheckConstraint(
                condition=Q(carcass_weight_kg__gt=0),
                name="meat_carcass_weight_positive",
            ),
            models.CheckConstraint(
                condition=Q(meat_output_kg__gt=0),
                name="meat_output_weight_positive",
            ),
            models.CheckConstraint(
                condition=Q(byproduct_weight_kg__gte=0),
                name="meat_byproduct_weight_nonnegative",
            ),
        ]

    def clean(self):
        super().clean()
        if self.carcass_weight_kg and self.live_weight_kg:
            if self.carcass_weight_kg > self.live_weight_kg:
                raise ValidationError(
                    {"carcass_weight_kg": "Carcass weight cannot exceed live weight."}
                )
        if self.meat_output_kg and self.carcass_weight_kg:
            if self.meat_output_kg > self.carcass_weight_kg:
                raise ValidationError(
                    {"meat_output_kg": "Meat output cannot exceed carcass weight."}
                )
        if self.byproduct_weight_kg and self.carcass_weight_kg:
            if self.meat_output_kg + self.byproduct_weight_kg > self.carcass_weight_kg:
                raise ValidationError(
                    {
                        "byproduct_weight_kg": (
                            "Meat and byproduct weights cannot exceed carcass weight."
                        )
                    }
                )

    @property
    def meat_sold_kg(self):
        return sum(line.quantity_kg for line in self.sale_lines.all())

    @property
    def meat_available_kg(self):
        return self.meat_output_kg - self.meat_sold_kg


class MeatSale(SaleBase):
    pass


class MeatSaleLine(models.Model):
    sale = models.ForeignKey(
        MeatSale,
        on_delete=models.PROTECT,
        related_name="lines",
    )
    batch = models.ForeignKey(
        MeatProcessingBatch,
        on_delete=models.PROTECT,
        related_name="sale_lines",
    )
    quantity_kg = models.DecimalField(
        max_digits=10,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    unit_price_per_kg = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity_kg__gt=0),
                name="meat_sale_quantity_positive",
            ),
            models.CheckConstraint(
                condition=Q(unit_price_per_kg__gt=0),
                name="meat_sale_price_positive",
            ),
        ]

    @property
    def line_total(self):
        return (self.quantity_kg * self.unit_price_per_kg).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )


class Machine(models.Model):
    class MachineType(models.TextChoices):
        TRACTOR = "tractor", "Tractor"
        HARVESTER = "harvester", "Harvester"
        LOADER = "loader", "Loader"
        TRUCK = "truck", "Truck"
        OTHER = "other", "Other"

    asset_code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=120)
    machine_type = models.CharField(max_length=16, choices=MachineType.choices)
    make_model = models.CharField(max_length=120, blank=True)
    purchase_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["name", "id"]

    def __str__(self):
        return f"{self.asset_code} - {self.name}"


class MachineUsage(models.Model):
    machine = models.ForeignKey(
        Machine,
        on_delete=models.PROTECT,
        related_name="usage_records",
    )
    usage_date = models.DateField(default=timezone.localdate)
    hours = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    operator = models.CharField(max_length=120, blank=True)
    activity = models.CharField(max_length=120, blank=True)
    field_activity = models.ForeignKey(
        FieldActivity,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="machine_usage",
    )
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="machine_usage_records",
    )

    class Meta:
        ordering = ["-usage_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(hours__gt=0),
                name="machine_usage_hours_positive",
            ),
        ]


class MachineFuelLog(models.Model):
    machine = models.ForeignKey(
        Machine,
        on_delete=models.PROTECT,
        related_name="fuel_logs",
    )
    inventory_item = models.ForeignKey(
        InventoryItem,
        on_delete=models.PROTECT,
        related_name="machine_fuel_logs",
    )
    fuel_date = models.DateField(default=timezone.localdate)
    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    stock_movement = models.OneToOneField(
        "StockMovement",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="machine_fuel_log",
    )
    expense = models.ForeignKey(
        Expense,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="machine_fuel_logs",
    )
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="machine_fuel_logs",
    )

    class Meta:
        ordering = ["-fuel_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="machine_fuel_quantity_positive",
            ),
        ]


class MachineRepair(models.Model):
    machine = models.ForeignKey(
        Machine,
        on_delete=models.PROTECT,
        related_name="repairs",
    )
    repair_date = models.DateField(default=timezone.localdate)
    description = models.TextField()
    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="machine_repairs",
    )
    expense = models.ForeignKey(
        Expense,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="machine_repairs",
    )
    downtime_hours = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0"))],
    )
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="machine_repairs",
    )

    class Meta:
        ordering = ["-repair_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(downtime_hours__gte=0),
                name="machine_repair_downtime_nonnegative",
            ),
        ]


class CashbookEntry(models.Model):
    class EntryType(models.TextChoices):
        OPENING = "opening", "Opening balance"
        INFLOW = "inflow", "Money in"
        OUTFLOW = "outflow", "Money out"

    class PaymentMethod(models.TextChoices):
        CASH = "cash", "Cash"

    account = models.ForeignKey(
        CashbookAccount,
        on_delete=models.PROTECT,
        related_name="entries",
    )
    entry_type = models.CharField(max_length=8, choices=EntryType.choices)
    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    transaction_date = models.DateField(default=timezone.localdate)
    category = models.CharField(max_length=64, blank=True)
    description = models.TextField(blank=True)
    description_ur = models.TextField(blank=True)
    reference = models.CharField(max_length=100, blank=True)
    payment_method = models.CharField(
        max_length=20,
        choices=PaymentMethod.choices,
        default=PaymentMethod.CASH,
    )
    purchase = models.ForeignKey(
        Purchase,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="cashbook_entries",
    )
    expense = models.ForeignKey(
        Expense,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="cashbook_entries",
    )
    animal_purchase = models.ForeignKey(
        AnimalPurchase,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="cashbook_entries",
    )
    silage_sale = models.ForeignKey(
        SilageSale,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="cashbook_entries",
    )
    meat_sale = models.ForeignKey(
        MeatSale,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="cashbook_entries",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cashbook_entries",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-transaction_date", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="cashbook_entry_amount_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        purchase__isnull=True,
                        expense__isnull=True,
                        animal_purchase__isnull=True,
                        silage_sale__isnull=True,
                        meat_sale__isnull=True,
                    )
                    | Q(
                        purchase__isnull=False,
                        expense__isnull=True,
                        animal_purchase__isnull=True,
                        silage_sale__isnull=True,
                        meat_sale__isnull=True,
                        entry_type="outflow",
                    )
                    | Q(
                        purchase__isnull=True,
                        expense__isnull=False,
                        animal_purchase__isnull=True,
                        silage_sale__isnull=True,
                        meat_sale__isnull=True,
                        entry_type="outflow",
                    )
                    | Q(
                        purchase__isnull=True,
                        expense__isnull=True,
                        animal_purchase__isnull=False,
                        silage_sale__isnull=True,
                        meat_sale__isnull=True,
                        entry_type="outflow",
                    )
                    | Q(
                        purchase__isnull=True,
                        expense__isnull=True,
                        animal_purchase__isnull=True,
                        silage_sale__isnull=False,
                        meat_sale__isnull=True,
                        entry_type="inflow",
                    )
                    | Q(
                        purchase__isnull=True,
                        expense__isnull=True,
                        animal_purchase__isnull=True,
                        silage_sale__isnull=True,
                        meat_sale__isnull=False,
                        entry_type="inflow",
                    )
                ),
                name="cashbook_entry_source_and_direction_valid",
            ),
            models.UniqueConstraint(
                fields=["account"],
                condition=Q(entry_type="opening"),
                name="one_cashbook_opening_entry_per_account",
            ),
        ]

    def __str__(self):
        return f"{self.account}: {self.entry_type} {self.amount}"


class StockMovement(models.Model):
    class MovementType(models.TextChoices):
        OPENING = "opening", "Opening balance"
        RECEIPT = "receipt", "Receipt"
        ISSUE = "issue", "Issue"
        ADJUSTMENT_IN = "adjustment_in", "Positive adjustment"
        ADJUSTMENT_OUT = "adjustment_out", "Negative adjustment"

    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.PROTECT,
        related_name="stock_movements",
    )
    purchase_line = models.OneToOneField(
        PurchaseLine,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="stock_movement",
    )
    movement_type = models.CharField(max_length=20, choices=MovementType.choices)
    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(0.001)],
    )
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_movements",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="stock_movement_quantity_positive",
            ),
            models.UniqueConstraint(
                fields=["item"],
                condition=Q(movement_type="opening"),
                name="one_opening_movement_per_item",
            ),
        ]

    def __str__(self):
        return f"{self.item.sku}: {self.movement_type} {self.quantity}"
