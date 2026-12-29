# Agri360 — Phase 3 Operational Application Plan

## Delivery approach

- Continue on `feature/agri360-phase-2-completion` for now; preserve the current branch and its history.
- Do not merge, reset, rebase, force-push, or modify foundation/backup branches.
- Treat Phase 2 as an active dependency until its remaining release gates are verified.
- Build on the existing Django application and APIs. Do not introduce a separate frontend framework without a demonstrated need.
- Deliver small increments with migrations (when required), automated tests, documentation, and Codespaces verification.

## Phase 3 objective

Provide a usable daily operations application for the farm and associated businesses, covering agriculture, silage, livestock, meat processing, inventory, machinery/assets, and workforce. Operational records must connect to inventory movements and finance without creating duplicate sources of truth.

## Existing foundation discovered

The current branch already contains Django models and APIs for:
- Farm fields, crops, crop seasons, field activities, and harvest records.
- Inventory items, stock movements, purchases, and expenses.
- Silage batches, sales, and linked customer receipts.
- Livestock animals, weights, feed events, animal purchases, and linked payments.
- Meat sales and linked receipts (existing model/finance integration).
- Machinery, usage, fuel logs, repairs, and related expenses.
- Workforce endpoints.

The repository currently exposes these mainly as authenticated JSON APIs. The Phase 3 gap is to turn them into coherent, role-appropriate browser workflows, improve operational summaries, and close missing validation/reporting gaps.

## Delivery milestones

### 3.1 — Operations application shell
- Add an authenticated operations home/dashboard with navigation to each operational module.
- Reuse the existing Django session, CSRF protection, styling conventions, and API layer.
- Provide English/Urdu labels and right-to-left layout support.
- Show actionable empty states, loading/error states, and clear permission errors.
- Keep Roznamcha accessible as the finance workspace.

### 3.2 — Agriculture operations
- Field and crop master-data screens.
- Crop-season planning by field, crop, planted area, planting date, and expected harvest date.
- Field activity recording with inventory consumption and linked costs.
- Harvest recording and season status progression.
- Views for planted area, upcoming harvests, harvest quantities, and field/season history.

### 3.3 — Silage production and sales
- Production batch entry with source harvest, input weight, bale count, bale weight, and production date.
- Available bales and batch traceability.
- Sales entry by customer and batch, with stock availability validation.
- Partial receipt recording and customer balances.
- Production/sales summaries and unit-cost visibility where source cost data supports it.

### 3.4 — Livestock operations
- Animal register and identification.
- Purchase and supplier linkage.
- Weight history and feed-event recording.
- Health/treatment records only after confirming the required data fields and workflow.
- Animal-level cost and weight-gain summaries based on recorded data; no invented estimates.

### 3.5 — Meat processing and sales
- Review existing meat models/API coverage and document the actual workflow before adding fields.
- Record processing batches/yield and trace source animals where supported.
- Record meat sales, customer balances, and linked receipts.
- Reconcile animal input, processed output, wastage/by-products, and sales quantities.

### 3.6 — Inventory, machinery, and workforce
- Stock-on-hand and reorder alerts from stock movements.
- Operational stock issues linked to field, feed, production, or machine activity.
- Machinery register, usage logs, fuel logs, repairs, and downtime.
- Workforce attendance/assignment workflows aligned to existing workforce models and permissions.
- Avoid duplicate expense or stock records when an operational event already creates a linked ledger entry.

### 3.7 — Operational dashboards and controls
- Department dashboards for agriculture, silage, livestock, meat, machinery, and workforce.
- Date, field, crop, batch, animal, customer, supplier, and department filters as appropriate.
- CSV exports and print-friendly operational reports.
- Role-based access, audit metadata, safe correction workflows, and concurrency/idempotency tests.
- Reconcile operational quantities and linked financial values against their source records.

## Cross-cutting acceptance criteria

- All financial values use Decimal and configured currency; no float arithmetic for money.
- Quantities use validated decimal units and explicit units of measure.
- Financial receipts/payments are created only through linked payment workflows.
- Stock changes are append-only movements and cannot create negative stock.
- Historical operational records are not silently deleted or overwritten.
- Writes are authenticated, CSRF-protected, permission-checked, atomic where multiple records change, and covered by tests.
- English and Urdu UI labels, validation, and status text are tested for key workflows.
- Each milestone includes user-facing documentation and a manual verification checklist.
- Run migration checks, Django system checks, focused tests, and the full suite in Codespaces before considering a milestone complete.

## First implementation sequence

1. Inspect and map the current models, API contracts, permissions, and tests for every module.
2. Implement the operations application shell and dashboard using the existing Django stack.
3. Complete Agriculture workflows end-to-end before expanding to the next department.
4. Continue through Silage, Livestock, Meat, Inventory/Machinery/Workforce, then operational dashboards.
5. Keep Phase 2 financial and OCR release gates visible; do not label Phase 2 or Phase 3 complete until verified.
