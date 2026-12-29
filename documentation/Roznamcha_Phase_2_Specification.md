# Agri360 Phase 2 — Urdu Roznamcha Digitisation

## Objective

Digitise the handwritten Urdu Roznamcha as a data-capture and verification workflow. This phase is not a general-ledger or accounting implementation. Existing core Expense, Purchase, CashbookEntry and payment endpoints remain the system of record where applicable; do not create duplicate expense/payment ledgers.

## Scope

1. Manual digital entry by owner or manager.
2. Google Forms intake through its linked Google Sheets response tab.
3. Import queue with duplicate detection and field validation.
4. Register scan/photo upload and OCR extraction into a draft.
5. Human review and correction before a draft is accepted.
6. Original source retention, source attribution, creator/import metadata and audit trail.
7. Basic daily register view with income, expenses and totals. Detailed accounting reports are out of scope.

## Transaction rules

- Record the full transaction amount, not merely the cash paid.
- Record each payment separately, allowing zero, partial, or full payment.
- Outstanding amount is calculated as transaction amount minus successful linked payments.
- For an expense of PKR 50,000 with PKR 20,000 paid, show total expense 50,000, paid 20,000, outstanding 30,000, status part_paid.
- A credit expense has paid 0 and outstanding equal to the full amount.
- An income receipt should likewise distinguish total amount due/received from each amount actually received. Do not treat an unpaid amount as cash received.
- Do not create cashbook entries for unpaid amounts. Only actual receipts/payments affect cashbook balances.
- Reject payment allocations that exceed the remaining amount due.
- Do not silently duplicate an expense, purchase, income or payment during a retry/import.

## Digital entry fields

Required:
- transaction date
- transaction direction: income or expense
- category
- total amount (PKR)
- Urdu or English description

Optional:
- department/business area
- supplier/customer/person name or reference
- invoice/voucher/reference number
- amount paid/received at entry time
- payment account/method
- Urdu and English descriptions
- source note and attachment/photo

Payment allocations should be stored as separate payment events using the existing linked payment workflow. A payment may be added later without editing the original transaction amount.

## Google Forms intake

Recommended flow:

Google Form → linked Google Sheets response tab → Agri360 import queue → validation/deduplication → manager review → create Agri360 transaction.

Proposed form questions:
- Entry date
- Income or expense
- Category
- Department/business area
- Description in Urdu
- Description in English (optional)
- Total amount (PKR)
- Amount paid/received now (default 0)
- Payment account/method (optional)
- Supplier/customer/person (optional)
- Voucher/invoice/reference (optional)
- Photo or receipt attachment (optional)

The form should not ask staff to calculate outstanding balance; Agri360 calculates it. Configure the linked response sheet's header mapping explicitly rather than assuming Google's default column labels. Imports must retain the Google Form response row identifier/timestamp and an idempotency key to prevent duplicate imports. File-upload answers require a separately configured Drive access flow; a Sheets cell containing a Drive URL is not itself the uploaded file bytes.

## OCR workflow

1. User uploads a legible page image or PDF.
2. Preserve the original file unchanged and assign a scan ID.
3. OCR service extracts page text and candidate rows, including Urdu text and numeric values.
4. Store raw OCR output separately from normalized candidate fields.
5. Mark extracted fields with confidence where the OCR provider supplies it.
6. Require human review of every candidate row, especially dates, digits, decimal amounts, income/expense direction and totals.
7. Reviewer corrects and accepts/rejects each row.
8. Only accepted rows can be converted into official transactions.
9. Preserve reviewer, review time, source scan and any correction history.

Do not assume handwriting recognition is accurate. The OCR provider/model must be benchmarked against real register pages before bulk digitisation. OCR must not create cashbook payment events unless the page explicitly records an actual payment and a reviewer confirms it.

## Security and audit

- Require authenticated owner/manager access for import review and acceptance.
- Keep original scans access-controlled; avoid public media URLs.
- Store source type (manual, Google Form, OCR), source reference, submitter/importer and review metadata.
- Use idempotency keys for Google Form imports and OCR row acceptance.
- Do not expose Google service-account credentials in the browser or commit them to Git.
- Keep a rejected/duplicate status and error reason rather than silently dropping rows.

## Acceptance criteria

- Manual entry supports income and expense records.
- Expense total and paid amount are distinct; unpaid and partially paid cases are represented correctly.
- Multiple later payments can be allocated without changing the original total.
- Google Form responses can be staged and imported without duplicate creation.
- A register scan can be uploaded and retained as a source document.
- OCR candidates remain drafts until a human accepts them.
- Urdu descriptions are preserved without transliteration or data loss.
- Each accepted record can be traced to its source and reviewer.

## Dependencies / items to confirm during implementation

- Google Form and linked response spreadsheet/tab, if already created.
- Google Drive file-upload access approach for form attachments.
- A small representative sample of register pages (clear photos/scans, including both income and expense pages) to evaluate Urdu handwriting OCR.
- OCR provider and credentials. No provider should be hard-coded until handwriting quality, privacy, cost and deployment constraints are assessed.

## Explicitly out of scope

- Double-entry accounting and chart of accounts.
- General ledger, trial balance, profit and loss, balance sheet.
- Supplier/customer statement reconciliation.
- Tax, depreciation and statutory accounting.
- Automated OCR posting without human verification.
