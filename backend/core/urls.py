from django.urls import path

from core import api

urlpatterns = [
    path("suppliers/", api.suppliers, name="supplier-list"),
    path("suppliers/<int:pk>/", api.supplier_detail, name="supplier-detail"),
    path("customers/", api.customers, name="customer-list"),
    path("customers/<int:pk>/", api.customer_detail, name="customer-detail"),
    path("inventory/items/", api.inventory_items, name="inventory-item-list"),
    path(
        "inventory/items/<int:pk>/",
        api.inventory_item_detail,
        name="inventory-item-detail",
    ),
    path(
        "inventory/stock-movements/",
        api.stock_movements,
        name="stock-movement-list",
    ),
]
