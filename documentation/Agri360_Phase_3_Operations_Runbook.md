# Agri360 Phase 3 — Operations Workspace Runbook

## Entry point

- Operations workspace: `/operations/`
- Finance and Roznamcha: `/roznamcha/`
- API base: `/api/v1/`

The operations page requires an authenticated Django session. Browser POST requests use the CSRF cookie and `X-CSRFToken` header. The JSON APIs also require authentication; workforce employee administration additionally requires Owner or Manager permission.

## Workflows currently connected

### Agriculture
- Create fields and crop master records.
- Plan crop seasons against fields and crops.
- Record field activities, optionally issuing inventory stock.
- Record harvest weights and advance crop season status.
- Review field, season, activity, and harvest lists.

### Silage
- Create production batches, optionally linked to a harvested crop season.
- Review available bale quantities.
- Record customer sales against batch availability.
- Record partial customer receipts through linked cashbook inflows.

### Livestock
- Register animals with supplier and purchase details.
- Record animal weight history.
- Record feed events; feed events issue feed inventory stock.
- Animal purchase payments remain available through the linked finance API.

### Meat
- Record processing batches against active animals.
- Validate carcass, meat, and byproduct weights against source weights.
- Processing moves the animal to Processed status.
- Sell meat against processing-batch available weight.
- Record partial receipts as linked cashbook inflows.

### Inventory and procurement
- Create supplier and customer master records.
- Create inventory items with units and reorder levels.
- Record supplier purchases with one or more purchase lines; purchases create stock receipts.
- Field activities, livestock feed events, and machine fuel logs create stock issues.
- Review on-hand quantities and low-stock alerts.

### Machinery
- Register machines and assets.
- Record usage hours and operator/activity information.
- Record diesel usage against diesel inventory; the API issues the stock.
- Record repairs, downtime, and optional supplier/expense links.

### Workforce
- Owner/Manager users can register employees and create weekly payroll periods.
- Payroll drafts accept reviewed payable days, gross pay, deductions and bonuses; net pay is calculated and validated.
- Managers approve drafts, post partial/final payments to the cashbook and employee ledger, and close a period only after every payroll record is fully paid.
- Employee accounts linked to an employee profile can self-service check in and check out.
- Automatic payroll calculation from attendance is not enabled; payroll amounts must be reviewed and entered by a manager.

## Important data-entry controls

- Use supplier/customer IDs shown in the master-data lists when recording transactions.
- Use inventory item IDs shown in the inventory list for operational stock issues.
- Purchase receipts must be entered through supplier purchases; do not manually create stock receipts.
- Feed and machine fuel transactions must be recorded through their operational endpoints so the stock issue is linked.
- Meat processing marks the animal as processed. Do not attempt to process the same animal twice.
- Sales are limited by available bales or meat weight.
- Customer receipts must be recorded through the relevant sale payment endpoint and a valid cash account.
- A cash account is created and managed in the finance workspace.
- Do not delete historical records directly in the database.

## Current limitations / remaining release gates

- Phase 3 is an implementation in progress, not yet production-certified.
- Browser forms currently use numeric record IDs in several workflows; searchable selectors and guided record pickers remain a usability improvement.
- Payroll workflow is now available, but automated attendance-to-payroll calculation, payslip output, and live bank reconciliation remain future work.
- Workforce manager attendance review/correction screens need completion.
- Meat byproduct inventory posting and full slaughter-to-stock traceability need a defined product/stock model before implementation.
- Machinery repair expense creation and approval should remain linked to the expense ledger; current API links an existing expense but does not automatically create one.
- Operational reports need more filters, exports, reconciliation checks, and department-level cost analysis.
- Urdu translation coverage across every field label, validation message, and API error is not complete.
- Automated API and browser tests have been added for the new operations dashboard and meat/machinery flows, but must be run in Codespaces before release.
- Live deployment, backup/restore, role matrix review, and real-world user acceptance remain required.

## Codespaces verification

From the repository root:

```bash
node --check backend/core/static/core/operations.js

cd backend
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test core.test_operations_dashboard
python manage.py test core.test_phase3_api
python manage.py test workforce.test_payroll_api
python manage.py test
```

If tests fail, retain the full traceback and fix the failure before merging. Do not merge the Phase 3 branch as part of this runbook.
