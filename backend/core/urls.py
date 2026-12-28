from django.urls import path

from core import api
from core import finance_api

urlpatterns = [
    path("suppliers/", api.suppliers, name="supplier-list"),
    path("suppliers/<int:pk>/", api.supplier_detail, name="supplier-detail"),
    path("customers/", api.customers, name="customer-list"),
    path("customers/<int:pk>/", api.customer_detail, name="customer-detail"),
    path("inventory/items/", api.inventory_items, name="inventory-item-list"),
    path(
        "inventory/items/<int:pk>/",
        api.inventory_item_detail_view,
        name="inventory-item-detail",
    ),
    path(
        "inventory/stock-movements/",
        api.stock_movements,
        name="stock-movement-list",
    ),
    path("purchases/", finance_api.purchases, name="purchase-list"),
    path("purchases/<int:pk>/", finance_api.purchase_detail, name="purchase-detail"),
    path(
        "purchases/<int:pk>/payments/",
        finance_api.purchase_payments,
        name="purchase-payments",
    ),
    path("expenses/", finance_api.expenses, name="expense-list"),
    path("expenses/<int:pk>/", finance_api.expense_detail, name="expense-detail"),
    path(
        "expenses/<int:pk>/payments/",
        finance_api.expense_payments,
        name="expense-payments",
    ),
    path(
        "cashbook/accounts/",
        finance_api.cashbook_accounts,
        name="cashbook-account-list",
    ),
    path(
        "cashbook/accounts/<int:pk>/",
        finance_api.cashbook_account_detail,
        name="cashbook-account-detail",
    ),
    path(
        "cashbook/entries/",
        finance_api.cashbook_entries,
        name="cashbook-entry-list",
    ),
]
