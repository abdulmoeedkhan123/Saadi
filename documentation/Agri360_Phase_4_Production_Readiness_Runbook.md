# Agri360 Phase 4 — Production Readiness Runbook

## Entry points

- Operations workspace: `/operations/`
- Finance workspace: `/roznamcha/`
- API base: `/api/v1/`

Phase 4 verification assumes authenticated sessions, valid CSRF handling for browser POST/PATCH requests, and role-based access enforcement for Owner/Manager/Employee workflows.

## Operational verification workflow

### 1) Workforce and payroll
- Create or open a payroll period as Manager.
- Review attendance events, apply approved corrections, and verify audit metadata.
- Preview payroll totals before approval.
- Approve and post payroll through linked finance flow.
- Confirm employee-visible status and manager-only controls.

### 2) Meat traceability and byproduct flow
- Record a processing batch for an active animal.
- Validate yield constraints (carcass + byproduct + wastage logic as implemented).
- Post byproduct inventory movement from processing output.
- Verify meat and byproduct stock updates and reconciled totals.

### 3) Reporting and reconciliation
- Run department summaries with date and entity filters.
- Export CSV for at least one agriculture, livestock, and machinery report.
- Compare operational totals with stock movement totals and linked finance values.
- Record any mismatch and block release until reconciled.

### 4) Localization and operator UX
- Verify English and Urdu labels/messages on core Phase 3/4 workflows.
- Verify validation and API error responses for required fields and invalid quantities.
- Verify loading/empty/error states communicate next actions to operators.

### 5) Release safety checks
- Validate role matrix across sample users.
- Execute backup/restore test on current production-like data.
- Perform smoke test after deployment candidate build.
- Confirm rollback steps and contacts are documented.

## Required controls during Phase 4

- Do not create manual stock/finance entries when operational flows already generate linked records.
- Do not bypass payroll approval or payment posting sequence.
- Do not allow duplicate processing for already processed animals.
- Keep quantity and currency precision stable across APIs and UI.
- Treat reconciliation mismatches as release blockers.

## Validation commands

From repository root:

```bash
node --check backend/core/static/core/operations.js

cd backend
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test core.test_operations_dashboard
python manage.py test core.test_phase3_api
python manage.py test
```

Add targeted test modules for new Phase 4 payroll, traceability, and reporting endpoints as they are introduced.

## Exit criteria

Phase 4 is considered complete only when:

- All defined release gates are closed.
- Focused and full test suites are green.
- Reconciliation checks are clean.
- Deployment, backup/restore, and rollback drills are verified.
- Product owner sign-off confirms production readiness.
