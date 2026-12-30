# Agri360 — Phase 4 Production Readiness Plan

## Delivery approach

- Build on the merged Phase 3 operations foundation on `main`.
- Keep Phase 4 focused on release hardening, reconciliation, and operator usability.
- Preserve existing financial and inventory source-of-truth rules; do not introduce duplicate posting paths.
- Deliver in small, test-backed increments with documentation and verified migration safety.

## Phase 4 objective

Move the operations workspace from implementation-in-progress to production-ready by closing the remaining release gates: payroll and attendance control workflows, meat traceability completion, reporting/export improvements, localization completion, and deployment/operational safety checks.

## Phase 4 scope

- Workforce payroll lifecycle (period setup, attendance review, approvals, posting, and payment linkage).
- Manager correction and audit workflows for workforce attendance.
- Meat byproduct and slaughter-to-stock traceability model completion.
- Department report filters, exports, and reconciliation views.
- Localization completion for English/Urdu labels, messages, and API error text.
- Production readiness controls (role matrix verification, backup/restore drills, and release checklist execution).

## Delivery milestones

### 4.1 — Workforce payroll lifecycle
- Add payroll-period management with explicit open/close state.
- Add manager attendance review/correction flows with audit metadata.
- Add payroll calculation review and approval stages.
- Add payroll posting to linked financial records through approved workflows only.
- Validate role boundaries (Owner/Manager/Employee) with permission-focused tests.

### 4.2 — Meat byproduct and traceability completion
- Define byproduct inventory items and posting workflow from meat processing.
- Link processing output to stock movements with clear unit handling.
- Add reconciliation checks from source animal weight to carcass/meat/byproduct outcomes.
- Extend tests for duplicate-processing prevention and quantity consistency.

### 4.3 — Reporting and exports
- Add common operational filters (date, department, field, crop, batch, animal, customer, supplier).
- Add CSV export support for operations summaries and key transaction lists.
- Add print-friendly views for daily/weekly operations reporting.
- Add cross-module reconciliation summaries (stock movements vs operational events vs finance totals).

### 4.4 — Localization and usability completion
- Complete English/Urdu coverage for key screens and API validation messages.
- Reduce numeric-ID-only data entry where practical with guided selectors/search inputs.
- Strengthen empty/loading/error UX states and actionable operator feedback.

### 4.5 — Production readiness and release gates
- Execute role matrix review across operations and finance.
- Run backup/restore drill and document recovery timings.
- Complete deployment checklist, smoke tests, and rollback plan.
- Run focused tests plus full suite and block release on unresolved failures.

## Cross-cutting acceptance criteria

- All stock and finance effects remain linked, append-only, and auditable.
- Decimal precision is consistent for quantity and money outputs in APIs and UI.
- No historical record deletions in operational workflows; corrections are explicit and traceable.
- Permission checks, CSRF protections, and atomic writes are retained for all mutating endpoints.
- Every completed milestone has tests and operator-facing runbook updates.

## Phase 4 implementation order

1. Complete payroll and attendance governance first (highest operational risk).
2. Complete meat byproduct inventory and traceability.
3. Implement reporting/export and reconciliation improvements.
4. Finish localization/usability gaps.
5. Execute production-readiness gates and release verification.
