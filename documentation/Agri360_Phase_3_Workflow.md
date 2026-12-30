# Agri360 Phase 3 Workflow

## Entry and security
- Access the operations workspace at `/operations/`.
- Users must be authenticated with a valid Django session.
- Browser write requests use CSRF cookie plus `X-CSRFToken`.
- API writes use authenticated endpoints under `/api/v1/`.

## Core workflow
1. Prepare and maintain master data (fields, crops, suppliers, customers, inventory items, animals, machinery, and workforce records).
2. Record department operations through module-specific workflows.
3. Let operational transactions create linked stock and finance effects through dedicated APIs.
4. Review dashboards and reports for reconciliation, exceptions, and follow-up actions.

## Department workflows

### Agriculture
- Create field and crop records.
- Plan crop seasons by field, crop, area, and timeline.
- Record field activities and optional inventory issues.
- Record harvest output and update season progression.

### Silage
- Create production batches with source and bale metrics.
- Track available bales per batch.
- Record customer sales with availability validation.
- Post partial receipts through linked payment endpoints.

### Livestock
- Register animals and supplier/purchase details.
- Record weight history.
- Record feed events with linked inventory stock issues.
- Post supplier/animal payment flows through finance APIs.

### Meat
- Create processing batches for active animals.
- Validate carcass/meat/byproduct weights.
- Update animal status to processed.
- Record meat sales and partial customer receipts.

### Inventory and procurement
- Maintain suppliers, customers, and inventory item master data.
- Record supplier purchases with purchase lines and stock receipts.
- Track on-hand stock and low-stock alerts.
- Ensure operational consumption is posted through linked events.

### Machinery
- Maintain machinery/assets register.
- Record usage and operator/activity details.
- Record fuel consumption with stock issue linkage.
- Record repairs, downtime, and optional expense linkage.

### Workforce
- Owner/Manager maintains employee records.
- Employee-linked users perform self check-in/check-out.
- Manager-level attendance/payroll administration remains permission-guarded.

## Integration and control rules
- Avoid duplicate manual ledger or stock entries when a workflow already posts linked records.
- Do not process the same animal multiple times.
- Do not exceed available stock/bale/meat quantities for sales or issues.
- Enter customer receipts only via linked sale payment endpoints.
- Preserve historical records and avoid direct data deletion.

## Reporting and release loop
- Use operations dashboards and filters for daily monitoring.
- Run reconciliation between operational quantities and financial values.
- Execute API and UI tests before release decisions.
- Keep Phase 3 marked in-progress until verification, deployment readiness, and user acceptance complete.
