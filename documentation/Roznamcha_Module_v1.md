# Agri360 Urdu Roznamcha — Phase 2 v1

## Purpose

The Roznamcha module digitises the daily cash register. It reuses the existing CashbookAccount and CashbookEntry models rather than creating a second, disconnected ledger.

The current v1 supports:
- Cashbook accounts with an opening balance.
- Daily money-in entries and their category.
- Cash outflows through the existing purchase and expense payment workflows.
- English and Urdu transaction descriptions.
- Creator and timestamp tracking.
- Date-filtered cashbook entries.
- Daily opening balance, income, expenses, and closing balance summary.

## API endpoints

All Roznamcha cashbook endpoints require an authenticated Django user in the Django `Owner` or `Manager` group. Django staff and superusers are also permitted. Other authenticated users receive HTTP 403.

### Accounts

- `GET /api/v1/cashbook/accounts/`
- `POST /api/v1/cashbook/accounts/`

Example account creation:

```json
{"name":"Main Cash","account_type":"cash","opening_balance":"250000.00"}
```

### Transactions

- `GET /api/v1/cashbook/entries/?from_date=2026-12-01&to_date=2026-12-31`
- `GET /api/v1/cashbook/entries/?account_id=1`
- `POST /api/v1/cashbook/entries/`

Example income entry:

```json
{"account_id":1,"entry_type":"inflow","amount":"12500.00","transaction_date":"2026-12-29","category":"potato_sale","description":"Potato sale","description_ur":"آلو کی فروخت","reference":"SALE-2026-014"}
```

Direct outflow entries are intentionally rejected. Record supplier purchases through the purchase workflow and general expenses through the expense workflow, then record their payments. This keeps payable balances and cash movement reconciled.

### Daily summary

- `GET /api/v1/cashbook/daily-summary/`
- `GET /api/v1/cashbook/daily-summary/?date=2026-12-29`
- `GET /api/v1/cashbook/daily-summary/?date=2026-12-29&account_id=1`

The response includes per-account and combined opening balance, total income, total expenses, and closing balance. Opening balance includes the account's opening entry and all prior net movements. Today's income and expenses are shown separately.

## Database migration

```bash
python manage.py migrate
python manage.py makemigrations --check --dry-run
python manage.py check
```

## Tests

```bash
python manage.py test core
```

The Roznamcha tests cover Urdu description storage and daily summary calculations.

## Important limitations before production

- The current API uses the project's existing authenticated-session pattern. Cashbook accounts, entries, payment creation, and daily summary are restricted to Owner/Manager groups (plus Django staff/superusers). Review role assignments before production.
- The daily summary is a cashbook summary, not a profit-and-loss statement.
- Cashbook transaction edit/reversal workflow and approval workflow need a controlled audit design before production.
- The frontend form, Urdu RTL layout, receipt attachment, and printable daily report are the next delivery items.
- Confirm the final categories and account names against the original handwritten Roznamcha before importing historical records.
