# AppSheet API Integration

This repository provides the Django API that AppSheet can use. The AppSheet app
itself must be created in AppSheet because AppSheet account and workspace
configuration is external to this repository.

## 1. Deploy and secure the API

The API must be available over HTTPS. A public localhost URL cannot be used by
AppSheet.

Recommended production settings:

- Set `DEBUG=False`.
- Set a unique `SECRET_KEY`.
- Set `ALLOWED_HOSTS` to the deployed API hostname.
- Configure HTTPS and database credentials.
- Restrict API access to authenticated Django users.
- Add a dedicated AppSheet service account in Django Admin.

Do not put passwords or tokens into this repository or in committed AppSheet
table URLs.

## 2. Configure an AppSheet REST data source

Create or open an AppSheet app, then add a REST API data source for the base
URL:

```text
https://your-api.example.com/api/v1/
```

For each endpoint, configure:

| AppSheet action | Django endpoint | Method |
| --- | --- | --- |
| Read suppliers | `/suppliers/` | GET |
| Create supplier | `/suppliers/` | POST |
| Update/archive supplier | `/suppliers/{id}/` | PATCH or DELETE |
| Read/create customers | `/customers/` | GET or POST |
| Read/create inventory | `/inventory/items/` | GET or POST |
| Read/create stock movements | `/inventory/stock-movements/` | GET or POST |
| Read/create purchases | `/purchases/` | GET or POST |
| Record purchase payment | `/purchases/{id}/payments/` | POST |
| Read/create expenses | `/expenses/` | GET or POST |
| Record expense payment | `/expenses/{id}/payments/` | POST |
| Read/create cash accounts | `/cashbook/accounts/` | GET or POST |
| Read/create cashbook entries | `/cashbook/entries/` | GET or POST |
| Agriculture fields/crops/seasons | `/agriculture/fields/`, `/agriculture/crops/`, `/agriculture/seasons/` | GET or POST |
| Agriculture activities/harvests | `/agriculture/activities/`, `/agriculture/harvests/` | GET or POST |
| Silage batches/sales/payments | `/silage/batches/`, `/silage/sales/`, `/silage/sales/{id}/payments/` | GET or POST |
| Livestock animals/weights/feed | `/livestock/animals/`, `/livestock/animals/{id}/weights/`, `/livestock/feed-events/` | GET or POST |
| Livestock purchase payment | `/livestock/animals/purchases/{id}/payments/` | POST |

Use `appsheet-openapi.yaml` for request and response schemas. AppSheet table
configuration is still controlled in the AppSheet app editor.

## 3. Authentication

The current API requires an authenticated Django session and CSRF protection.
That setup is appropriate for browser users, but AppSheet REST actions need
service authentication.

Before connecting AppSheet in production, add a bearer-token or API-key
authentication method to `api_endpoint()`. Store the AppSheet credential in
AppSheet's secret property or authentication settings; never commit it.

The first test should use a dedicated read-only or least-privileged service
account. Do not reuse an owner or administrator account.

## 4. Requests

Send JSON requests with:

```text
Content-Type: application/json
```

List endpoints return:

```json
{"results": []}
```

Validation failures return:

```json
{"errors": {"field_name": ["Error message"]}}
```

Use English and Urdu names as separate fields:

- `name_en`
- `name_ur`

## 5. AppSheet table setup

Recommended initial tables:

1. Suppliers
2. Customers
3. Inventory Items
4. Purchases
5. Purchase Payments
6. Expenses
7. Expense Payments
8. Cashbook Accounts
9. Cashbook Entries
10. Agriculture Fields
11. Crop Seasons
12. Field Activities
13. Harvest Records
14. Silage Batches
15. Silage Sales
16. Animals
17. Animal Weights
18. Feed Events

For each form:

- Use `id` as the key.
- Hide generated fields: totals, balances, payment status, and stock movement IDs.
- Use dropdown values for customers, suppliers, inventory items, accounts, crops,
  fields, and seasons.
- Add required-field and positive-number validation.
- Keep stock receipts as purchase lines; do not separately post a `receipt`
  stock movement.

## 6. Validation

Before daily use, test this sequence:

1. Create a supplier and inventory item.
2. Create a purchase with one or more lines.
3. Verify stock increased by the purchase quantity.
4. Record a partial and final purchase payment.
5. Verify account balances and purchase status.
6. Create an expense and record a partial payment.
7. Reject an outflow that is not linked to a purchase or expense.
8. Verify all results in the Django Admin and API.

## External steps

This repository cannot create or publish the AppSheet application, obtain your
AppSheet workspace credentials, or provision the HTTPS deployment. Complete
those steps in AppSheet and your hosting provider, then test against this API.
