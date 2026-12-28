from django.db import models
from django.core.validators import MinValueValidator
from django.conf import settings
from django.db.models import Q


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
