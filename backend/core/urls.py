from django.urls import path

from core import api
from core import agriculture_api
from core import finance_api
from core import finance_reports
from core import livestock_api
from core import meat_api
from core import machinery_api
from core import operations_api
from core import silage_api
from core import sheet_api

urlpatterns = [
    path("operations/summary/", operations_api.operations_summary, name="operations-summary"),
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
    path(
        "cashbook/daily-summary/",
        finance_api.cashbook_daily_summary,
        name="cashbook-daily-summary",
    ),
    path("finance/receivables/", finance_reports.customer_receivables, name="customer-receivables"),
    path("finance/supplier-ledger/", finance_reports.supplier_ledger, name="supplier-ledger"),
    path("finance/report/", finance_reports.financial_report, name="financial-report"),
    path("finance/cashbook/export.csv", finance_reports.cashbook_csv_export, name="cashbook-csv-export"),
    path("finance/cashbook/import-preview/", finance_reports.cashbook_csv_import_preview, name="cashbook-csv-import-preview"),
    path("agriculture/fields/", agriculture_api.fields, name="farm-field-list"),
    path("agriculture/crops/", agriculture_api.crops, name="crop-list"),
    path(
        "agriculture/seasons/",
        agriculture_api.crop_seasons,
        name="crop-season-list",
    ),
    path(
        "agriculture/activities/",
        agriculture_api.field_activities,
        name="field-activity-list",
    ),
    path(
        "agriculture/harvests/",
        agriculture_api.harvests,
        name="harvest-record-list",
    ),
    path("silage/batches/", silage_api.batches, name="silage-batch-list"),
    path("silage/sales/", silage_api.sales, name="silage-sale-list"),
    path(
        "silage/sales/<int:pk>/payments/",
        silage_api.sale_payments,
        name="silage-sale-payments",
    ),
    path("livestock/animals/", livestock_api.animals, name="animal-list"),
    path("meat/processing-batches/", meat_api.processing_batches, name="meat-processing-batches"),
    path("meat/sales/", meat_api.sales, name="meat-sales"),
    path("meat/sales/<int:pk>/payments/", meat_api.sale_payments, name="meat-sale-payments"),
    path("machinery/", machinery_api.machines, name="machine-list"),
    path("machinery/usage/", machinery_api.machine_usage, name="machine-usage-list"),
    path("machinery/fuel/", machinery_api.machine_fuel, name="machine-fuel-list"),
    path("machinery/repairs/", machinery_api.machine_repairs, name="machine-repair-list"),
    path(
        "livestock/animals/<int:pk>/weights/",
        livestock_api.animal_weights,
        name="animal-weight-list",
    ),
    path(
        "livestock/feed-events/",
        livestock_api.feed_events,
        name="feed-event-list",
    ),
    path(
        "livestock/animals/purchases/<int:pk>/payments/",
        livestock_api.animal_purchase_payments,
        name="animal-purchase-payments",
    ),
    path(
        "sheet-tables/<slug:table_slug>/",
        sheet_api.table_collection,
        name="sheet-table-list",
    ),
    path(
        "sheet-tables/<slug:table_slug>/<str:record_id>/",
        sheet_api.table_detail,
        name="sheet-table-detail",
    ),
]
