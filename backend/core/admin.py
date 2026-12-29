from django.contrib import admin

from core.models import (
    CashbookAccount,
    CashbookEntry,
    Customer,
    Expense,
    InventoryItem,
    Purchase,
    PurchaseLine,
    StockMovement,
    Supplier,
)


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ("name_en", "phone", "email", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name_en", "name_ur", "phone", "email")


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("name_en", "phone", "email", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name_en", "name_ur", "phone", "email")


@admin.register(InventoryItem)
class InventoryItemAdmin(admin.ModelAdmin):
    list_display = ("sku", "name_en", "category", "unit", "is_active")
    list_filter = ("category", "is_active")
    search_fields = ("sku", "name_en", "name_ur")


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ("item", "movement_type", "quantity", "created_by", "created_at")
    list_filter = ("movement_type", "created_at")
    search_fields = ("item__sku", "item__name_en", "notes")
    readonly_fields = (
        "item",
        "movement_type",
        "quantity",
        "notes",
        "created_by",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class ImmutableRegisterAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Purchase)
class PurchaseAdmin(ImmutableRegisterAdmin):
    list_display = ("id", "supplier", "purchase_date", "invoice_number")
    list_filter = ("purchase_date",)
    search_fields = ("supplier__name_en", "invoice_number")


@admin.register(PurchaseLine)
class PurchaseLineAdmin(ImmutableRegisterAdmin):
    list_display = ("purchase", "item", "quantity", "unit_cost")
    list_filter = ("item__category",)
    search_fields = ("purchase__invoice_number", "item__sku", "item__name_en")


@admin.register(Expense)
class ExpenseAdmin(ImmutableRegisterAdmin):
    list_display = ("expense_date", "category", "department", "amount", "supplier")
    list_filter = ("category", "department", "expense_date")
    search_fields = ("reference", "description", "supplier__name_en")


@admin.register(CashbookAccount)
class CashbookAccountAdmin(ImmutableRegisterAdmin):
    list_display = ("name", "account_type", "is_active")
    list_filter = ("account_type", "is_active")
    search_fields = ("name",)


@admin.register(CashbookEntry)
class CashbookEntryAdmin(ImmutableRegisterAdmin):
    list_display = (
        "transaction_date",
        "account",
        "entry_type",
        "amount",
        "category",
        "purchase",
        "expense",
    )
    list_filter = ("entry_type", "payment_method", "transaction_date")
    search_fields = ("reference", "category", "description")
