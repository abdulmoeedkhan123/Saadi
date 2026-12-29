# Agri360 Phase 2 Operations Runbook

## Roles and access
- Finance endpoints and the Roznamcha workspace are restricted to authenticated Owner/Manager users.
- Keep Django secret keys, database credentials, Google credentials and OCR provider keys in environment secrets. Never commit them.
- Use individual staff accounts. Disable accounts promptly when access is no longer required.
- OCR output is untrusted draft data. A reviewer must inspect and accept/reject it; acceptance is not posting.

## Daily operating procedure
1. Confirm the active cashbook account and opening balance before entering transactions.
2. Record cash income only when cash is actually received.
3. Record expenses at their full incurred amount. Enter the amount paid now separately; the unpaid balance remains a payable.
4. Use linked payment endpoints for purchase, expense, silage sale and animal purchase receipts/payments so the cashbook and source ledger reconcile.
5. Review the daily register and investigate unexpected balances before closing.
6. Export the cashbook CSV and store it in the approved, access-controlled backup location.

## Backup and restore
- Back up the production database using the database provider's consistent snapshot/backup facility at least daily; retain encrypted off-site copies according to the organisation's retention policy.
- Back up uploaded Roznamcha scans and other media separately from the database. A database-only backup does not preserve media files.
- Keep encryption keys and application secrets separately from backups.
- Test restoration into an isolated environment at least quarterly. Verify users, migrations, ledger counts, account balances, uploaded media and a sample of linked payments.
- Record backup time, backup identifier, restore-test date, operator and outcome. Do not test restore over production.

## Deployment checklist
1. Deploy from a reviewed commit; install pinned dependencies.
2. Set required environment variables and production database/media storage.
3. Run `python manage.py check --deploy`.
4. Run `python manage.py migrate --check` where supported, then `python manage.py migrate` during the approved release window.
5. Collect static assets and restart application workers.
6. Verify login, manager permissions, CSRF-protected scan upload, transaction entry, linked payment, CSV export and OCR draft review.
7. Confirm monitoring, error logging, database backup and media backup jobs are healthy.

## Reconciliation controls
- Cashbook inflows represent cash actually received, not invoices or credit sales.
- Cashbook outflows for purchases/expenses must remain linked to their source record.
- Never delete or edit posted financial history to correct an error. Use a documented correcting transaction/adjustment workflow approved by a manager.
- CSV import currently provides validation preview only. It does not persist an import batch or post rows. Do not treat a preview as an import.
- Keep an exported copy of source data before any bulk operation.

## Known release gates
- Run the full Django suite and migration check in Codespaces before merge.
- Browser-test CSRF on upload/review and manual income/expense entry.
- Validate financial totals against source ledgers using a representative, non-production dataset.
- XLSX ingestion, persisted import batches, customer receipt allocation UI, and complete report dimension filters remain separate release work until implemented and tested.
