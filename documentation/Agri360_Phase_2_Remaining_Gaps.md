# Agri360 Phase 2 — implementation status and remaining gates

## Implemented on `feature/agri360-phase-2-completion`
- Roznamcha manager workspace with English/Urdu toggle and RTL mode.
- Daily cashbook register, date/search filters, pagination and CSV export.
- Customer receivables and supplier ledger views based on existing source records.
- Cashbook financial summary and CSV export.
- OCR scan upload, draft review and bulk accept/reject; accepted OCR drafts remain unposted.
- CSRF cookie on workspace GET and a browser-style CSRF regression test.
- Manual cash-income and expense-entry form. Expenses are recorded at incurred value; only the amount entered as paid-now creates a linked cashbook outflow.
- Operations, backup/restore and OCR evaluation procedures.

## Still required before Phase 2 can be declared complete
1. **Customer credit/receipt workflow:** dedicated receivable/invoice creation and customer statement/ageing UI, with receipt allocation against the selected sale and partial receipts. Existing sales/payment APIs cover parts of this workflow but the Roznamcha workspace does not yet provide the complete UI.
2. **Supplier payment UI:** searchable supplier statement with a payment action per source record, using the existing linked payment endpoints.
3. **Spreadsheet import:** persisted import batches, row-level staging/status/error records, duplicate fingerprints across batches, reviewer approval and atomic posting. Current endpoint is preview-only. XLSX support is not yet delivered.
4. **Reporting:** complete category, department, customer and supplier filters; ageing buckets; print-friendly statements and reconciliation tests.
5. **Audit and correction:** explicit correction/reversal workflow, immutable audit history for financial changes, and idempotency keys for retry-safe external submissions.
6. **OCR quality evidence:** create and label the evaluation corpus, run the agreed benchmark and publish measured metrics. The evaluation protocol is documented but no accuracy claim is made.
7. **Release verification:** run migration checks, Django checks, focused and full tests in Codespaces; verify all workflows in a browser and reconcile a representative dataset.

A passing test suite is necessary but does not by itself satisfy the remaining functional and operational gates above.
