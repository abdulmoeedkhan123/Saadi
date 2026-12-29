# Agri360 Workforce Foundation

This branch adds the first Django workforce module for Saadi / Agri360.

## Scope in this release

- Employee master records with English and Urdu names, employee codes, pay type, agreed pay and optional Django account link.
- Worker self-service daily check-in and check-out. GPS coordinates and reported accuracy are stored only at the attendance events; this is not continuous tracking.
- Manager-only employee creation and ledger entry creation. Workers can read only their own attendance and employee ledger.
- Employee ledger distinguishes `employee_receivable` (worker owes owner) from `employee_payable` (owner owes worker). Entries are append-only; corrections use reversal entries.
- Weekly payroll period and payroll record data structures, with Thursday pay-date validation and net-pay validation.
- Django admin registrations and initial API tests.

## API

All routes require an authenticated Django session.

| Method | Endpoint | Access |
|---|---|---|
| GET, POST | `/api/v1/workforce/employees/` | Owner / Manager |
| GET, POST | `/api/v1/workforce/attendance/` | Worker (own records), Owner / Manager (read all) |
| GET, POST | `/api/v1/workforce/employee-ledger/` | Worker (own read only), Owner / Manager |
| GET | `/api/v1/workforce/payroll-periods/` | Owner / Manager |

Workers need a Django user account linked to their Employee record. Create the groups `Owner` and `Manager` in Django admin and assign management users to one of them. Django staff and superuser accounts are also treated as managers.

### Check in

POST JSON to `/api/v1/workforce/attendance/`:

```json
{
  "action": "check_in",
  "latitude": "31.1704",
  "longitude": "72.7097",
  "accuracy_m": "12.5"
}
```

Check out uses `"action": "check_out"` and may include the new GPS reading. A worker can check in and out once per Pakistan local calendar date. GPS is optional, since phone location permissions or reception may be unavailable.

### Employee ledger

Manager POST fields: `employee_id`, `balance_side`, `effect`, `entry_type`, `amount`, and optional descriptions/reference/date. Balance sides are `employee_receivable` and `employee_payable`; effects are `increase` and `decrease`. Use a reversal entry referencing `reversal_of` to correct a prior entry.

## Run locally in Codespaces

From the repository root:

```bash
cd backend
python -m pip install -r requirements.txt
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate
python manage.py test workforce
```

The repository uses PostgreSQL. Set `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, and `POSTGRES_PORT` for the Codespace database before running migrations. Do not commit credentials.

## Important limitations before production

This is a backend foundation, not a completed payroll product. Payroll calculation, attendance approval/correction audit trail, payroll payment allocation into the existing cashbook, employee-to-cashbook payment reconciliation, leave rules, overtime, and manager-facing UI remain to be implemented and tested. Do not use payroll totals as authoritative until those workflows are complete and independently reconciled. Obtain worker notice/consent for GPS attendance and provide a manual correction route for location failures.
