# Agri360 Phase 2 — Roznamcha finance integration

## Scope delivered in this branch

This branch adds a controlled bridge from a reviewed OCR draft row into the existing Agri360 finance models.

- `OCRDraftRow` now records optional links to the created `Expense` and/or `CashbookEntry`, plus a posting timestamp.
- `POST /api/v1/roznamcha/draft-rows/<uuid:row_id>/post/` is restricted to Owner/Manager/staff/superuser users, consistent with the existing Roznamcha API permission helper.
- Only an OCR row with status `accepted` can be posted.
- Posting is atomic and checks for an existing posting to prevent normal duplicate submissions.
- Expense rows create a core `Expense`. An optional `paid_amount` creates an outflow `CashbookEntry`; a zero paid amount leaves the expense outstanding.
- Income rows create an inflow `CashbookEntry` and require an active cashbook account.
- Posted references and timestamp are exposed in Django admin as read-only audit information.

## Existing finance capabilities reused

The core finance module already contains:
- Expense categories and departments.
- Cashbook accounts and entries.
- Purchase and expense payment endpoints supporting partial payments and rejecting payments above the outstanding amount.
- Daily cashbook summary endpoint.

This work deliberately reuses those models rather than creating a parallel cashbook.

## Posting request

Example expense post:

```json
{
  "account_id": 1,
  "paid_amount": "1000",
  "category": "fuel",
  "department": "machinery",
  "reference": "ROZ-REGISTER-001"
}
```

For an expense of PKR 2,500, this creates the expense for PKR 2,500 and records a PKR 1,000 cashbook outflow. The remaining PKR 1,500 is reflected by the existing Expense.amount_due property.

Example income post:

```json
{
  "account_id": 1,
  "category": "roznamcha_income",
  "reference": "ROZ-REGISTER-002"
}
```

Income is posted as a cashbook inflow for the extracted amount.

## Not yet delivered / acceptance criteria for the rest of Phase 2

This is an initial backend integration, not a completed Phase 2 release.

1. Customer credit income needs a customer receivables ledger and receipt allocation; it must not be represented as cash received before collection.
2. Supplier credit and partial payment need a consistent supplier payable view across purchases and standalone expenses.
3. Add a dedicated Roznamcha transaction-entry UI and bilingual validation/help text.
4. Add review screens, bulk review controls, and clear posted/unposted indicators.
5. Add a purpose-built Roznamcha CSV/Google Sheets import/export workflow with duplicate detection and import logs. The existing generic Google Sheets tables are not a Roznamcha transaction importer.
6. Add date-range, department, category, cash/bank and outstanding-balance reports.
7. Add stronger concurrency/idempotency tests, API permission tests, and run the full Django suite plus migration checks in Codespaces/CI.
8. Validate OCR against representative real register pages and retain human review as mandatory.

## Validation status

The implementation includes tests for approved expense posting, partial payment, duplicate posting rejection, and rejection of unaccepted rows. These tests have been added but have not been executed by the GitHub file-editing workflow. Run in Codespaces:

```bash
cd backend
python manage.py makemigrations --check --dry-run
python manage.py check
python manage.py test roznamcha
python manage.py test
```

Do not deploy or merge until these commands pass and the migration is reviewed.
