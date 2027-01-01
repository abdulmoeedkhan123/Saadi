# Phase 3 — Owner Intelligence

## Reporting rules

The reporting API is read-only and derives results from existing operation and ledger records.

- Periods are month, year, custom date range, or current month by default.
- Custom periods use inclusive `start_date` and `end_date` values in `YYYY-MM-DD` format.
- Revenue is recognized on sale date.
- Expenses are recognized on expense date and grouped by department.
- Inventory purchases are acquisition costs, not profit expense until inventory is issued.
- Inventory issues use weighted-average receipt cost.
- Animal purchases are direct livestock cost on purchase date.
- Receivable and payable balances use existing due amounts.
- A balance older than 30 days is reported as overdue. The system has no contractual due-date field yet.

## Owner API

All endpoints require authentication and Owner group membership or superuser status:

- `GET /api/v1/reporting/cost-allocation-rules/`
- `GET /api/v1/reporting/period-profit/`
- `GET /api/v1/reporting/departments/`
- `GET /api/v1/reporting/position/`
- `GET /api/v1/reporting/unit-economics/`
- `GET /api/v1/reporting/alerts/`
- `GET /api/v1/reporting/dashboard/`

## Period parameters

- `month=YYYY-MM`
- `year=YYYY`
- `start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`

The month, year, and custom-range parameters are mutually exclusive. Without parameters, the current month is used.

## Limitations

- Weighted inventory cost uses known purchase receipt costs and gives unknown opening/adjustment quantities a zero unit cost.
- No contractual payment due dates exist, so 30 days is the reporting overdue policy.
- Profit does not yet allocate shared machinery overhead or crop season costs across silage batches.
- Agricultural crop sales are not modeled as a sale ledger, so crop unit economics currently report harvest and cost but no crop revenue.
