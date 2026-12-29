# Agri360 — Roznamcha Phase 2 completion plan

## Delivery branch
`feature/agri360-phase-2-completion`

This work continues from the merged Phase 2 finance-posting integration. The original foundation branch and local backup are not to be reset or force-updated.

## Scope and acceptance criteria

### Phase 2.1 — Transaction entry and daily register UI
- Build a responsive, bilingual English/Urdu Roznamcha workspace.
- Support manual income and expense entry, date, amount, category, department, customer/supplier, cash/credit status, account, reference, and notes.
- Provide daily register view, totals, search, filters, pagination, and detail/edit flows with role-based permissions.
- Preserve the existing OCR review workflow; OCR output remains a draft until a manager verifies and posts it.

### Phase 2.2 — Customer receivables / credit income
- Record credit income as a receivable, not as cash received.
- Support customer, original amount, due date, reference, notes, and outstanding balance.
- Support one or more receipts against a receivable, including partial receipts.
- Each receipt creates a cashbook inflow only for the amount actually collected.
- Prevent overpayment, duplicate allocation, and deletion of posted financial history.
- Show customer statement and ageing/outstanding summaries.

### Phase 2.3 — Supplier payables and partial payments
- Provide one supplier ledger covering both purchase invoices and standalone expenses.
- Reuse current Purchase, Expense and CashbookEntry records; avoid duplicate payable totals.
- Display original amount, paid amount, balance, due date/reference, and status.
- Keep partial payment validation consistent and prevent payment above outstanding amount.
- Provide supplier statement and consolidated payable summary.

### Phase 2.4 — Bilingual UX and review workflow
- Add consistent Urdu/English labels, validation messages, date/number formatting, and RTL layout.
- Add OCR review queue, row edit/accept/reject actions, bulk review where safe, and clear posted/unposted state.
- Keep audit metadata (reviewer, timestamps, posting links) visible to authorised managers.

### Phase 2.5 — Spreadsheet import/export
- Add Roznamcha-specific CSV/XLSX import and export, including Google Sheets-compatible CSV.
- Validate rows before import and show a preview/error report.
- Use a stable external reference/fingerprint for duplicate detection.
- Keep imports staged for review; never silently post unverified financial rows.
- Record import batch, source, row number, status, and error details.

### Phase 2.6 — Financial reporting
- Add date-range reports for income, expenses, net cash movement, receivables, payables, and unpaid balances.
- Filter by department, category, customer, supplier, cashbook account, and transaction type.
- Reconcile totals to the existing cashbook and finance ledgers.
- Provide CSV export and print-friendly reports.

### Remaining completion and hardening
- Add API and model tests for permissions, credit/partial payments, import duplicate handling, report reconciliation, and concurrency/idempotency.
- Add representative Urdu register OCR evaluation fixtures and document measured extraction quality.
- Add deployment, backup/restore, access-control, audit, and operational runbooks.
- Run migration checks, Django checks, focused tests, and the full suite in Codespaces/CI before merge.
- Do not enable automatic OCR posting.

## Architecture constraints
- Existing Django backend is the current application surface; repository inspection did not identify a separate frontend project at the repository root. Phase 2.1 must first establish the appropriate UI surface within the existing project rather than assume a React/Vue app exists.
- Reuse existing `Customer`, `Supplier`, `Purchase`, `Expense`, `CashbookAccount`, and `CashbookEntry` models.
- Credit income must not be recorded as a cashbook inflow until a receipt is collected.
- Supplier payable reporting must not count the same liability twice when purchase and expense payment records are aggregated.
- All money values use Decimal and the configured currency (PKR); never use floating-point arithmetic for accounting.
- Financial writes must be atomic, permission-checked, auditable, and protected against duplicate posting.

## Delivery sequence
Implement in small reviewable increments on this branch. Each increment should include migrations, tests, and documentation; run tests in Codespaces before opening or merging the final pull request. A feature is not considered complete merely because its code has been committed: it must pass migration checks, system checks, tests, and manual workflow verification.
