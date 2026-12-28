# Saadi
saad farming, cattle and silage project 

## Delivery milestones

1. **Digital registers:** purchases, expenses, suppliers, customers, inventory,
   and cashbook; reconcile migrated daily registers before retiring them.
2. **Complete operations:** agriculture, silage, livestock, meat, and machinery
   with associated costs.
3. **Owner intelligence:** profitability, cost analysis, departmental
   dashboards, and alerts.
4. **Predictive intelligence:** validated yield, inventory, demand, livestock,
   and financial forecasts.

## Digital register API

The first register endpoints are under `/api/v1/` and require an authenticated
Django user. Unsafe requests use Django's normal session and CSRF protections.
JSON write requests must set `Content-Type: application/json`.

| Resource | Endpoints |
| --- | --- |
| Suppliers | `GET, POST /api/v1/suppliers/`; `GET, PATCH, DELETE /api/v1/suppliers/{id}/` |
| Customers | `GET, POST /api/v1/customers/`; `GET, PATCH, DELETE /api/v1/customers/{id}/` |
| Inventory items | `GET, POST /api/v1/inventory/items/`; `GET, PATCH, DELETE /api/v1/inventory/items/{id}/` |
| Stock movements | `GET, POST /api/v1/inventory/stock-movements/` |
| Purchases | `GET, POST /api/v1/purchases/`; `GET /api/v1/purchases/{id}/`; `POST /api/v1/purchases/{id}/payments/` |
| Expenses | `GET, POST /api/v1/expenses/`; `GET /api/v1/expenses/{id}/`; `POST /api/v1/expenses/{id}/payments/` |
| Cashbook accounts | `GET, POST /api/v1/cashbook/accounts/`; `GET, PATCH, DELETE /api/v1/cashbook/accounts/{id}/` |
| Cashbook entries | `GET, POST /api/v1/cashbook/entries/` |
| Agriculture | `GET, POST /api/v1/agriculture/fields/`, `/crops/`, `/seasons/`, `/activities/`, `/harvests/` |
| Silage | `GET, POST /api/v1/silage/batches/`; `GET, POST /api/v1/silage/sales/`; `POST /api/v1/silage/sales/{id}/payments/` |
| Livestock | `GET, POST /api/v1/livestock/animals/`; `GET, POST /api/v1/livestock/animals/{id}/weights/`; `GET, POST /api/v1/livestock/feed-events/`; `POST /api/v1/livestock/animals/purchases/{id}/payments/` |

Supplier and customer records accept `name_en`, `name_ur`, `phone`, `email`,
`address_en`, `address_ur`, and `notes`. Inventory items accept `sku`,
`name_en`, `name_ur`, `category`, `unit`, and `reorder_level`. Lists return
`{"results": [...]}` and hide inactive records unless
`?include_inactive=true` is supplied. DELETE archives a record rather than
removing its history.

Stock movements use a positive `quantity` and one of `opening`, `receipt`,
`issue`, `adjustment_in`, or `adjustment_out`; the API derives each item's
current stock from those append-only movements and rejects issues that exceed
available stock. The movement collection accepts `?item_id={id}` to filter
history. Purchases require a supplier and at least one item line; each
successful purchase atomically creates its stock receipts. A receipt cannot
also be entered manually as a stock movement.

Expenses and purchases may be unpaid, partially paid, or fully paid. Each
payment is an immutable, linked cashbook outflow, and the paid and due amounts
are calculated from those entries. The first release tracks cash accounts only;
opening balances and other inflows are recorded in the cashbook, while outflows
must be linked to a purchase or expense. Account balances are derived from the
ledger. Bank accounts and bank payment methods are deferred. Currency defaults
to PKR and can be configured with the
`CURRENCY_CODE` environment variable. Purchase totals use quantity × unit cost
with currency rounding to two decimals; taxes and discounts are not included in
this initial register.

English and Urdu names are stored separately so AppSheet can present localized
forms without changing API field identifiers.

AppSheet integration instructions and an OpenAPI contract are available in
[APPSHEET_SETUP.md](APPSHEET_SETUP.md) and [appsheet-openapi.yaml](appsheet-openapi.yaml).

These APIs are the backend foundation, not yet the milestone's register
retirement point: AppSheet forms, importing existing records, reconciliation
reports, and a transaction correction/reversal workflow must be completed and
validated before duplicate daily registers are discontinued.
