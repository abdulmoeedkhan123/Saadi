# Agri360 Roznamcha OCR — Implementation Status

## Implemented in this branch

- New Django app: `roznamcha`.
- `RegisterScan` model stores the original uploaded JPG/JPEG/PNG/WEBP/PDF, original filename, page classification fields, register date, status, uploader and reviewer metadata.
- `OCRDraftRow` model stores candidate rows separately from official finance records. It preserves Urdu description, optional English description, amount, date, raw OCR text, optional confidence and review status.
- Authenticated Owner/Manager API:
  - `GET/POST /api/v1/roznamcha/scans/`
  - `GET/PATCH /api/v1/roznamcha/scans/<uuid>/`
  - `POST /api/v1/roznamcha/scans/<uuid>/draft-rows/`
  - `PATCH /api/v1/roznamcha/draft-rows/<uuid>/review/`
- Admin screens for scans and candidate rows.
- Tests for upload, invalid file extension, draft row creation, review and required fields before acceptance.
- Media URL/storage configured for local development.

## Important current limitation

This is the scan intake and human-review foundation, not a functioning Urdu handwriting OCR engine yet. No OCR provider has been configured, so uploaded scans are queued with an explicit processing note and no OCR text is fabricated. Automatic income/expense classification is also not yet performed by a model. The detected type field is reserved for the OCR/classification provider output; the manager can correct the page type manually.

## Next implementation work

1. Choose and configure a handwriting-capable OCR/vision provider after evaluating the real register sample pages.
2. Implement asynchronous processing for page rotation/orientation, page-type detection, Urdu text extraction, row segmentation and confidence capture.
3. Add idempotent OCR reprocessing and failure/retry controls.
4. Build a frontend review screen with original scan beside extracted candidate rows.
5. Add Google Form response import from a specifically mapped linked Google Sheet, with response-row idempotency.
6. After a row is accepted, add a separate explicit conversion action to create the appropriate official transaction. Do not automatically post OCR output to Expense or CashbookEntry.

## Local validation

From the Codespaces terminal:

```bash
cd backend
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test roznamcha
python manage.py migrate
```

If `makemigrations --check --dry-run` reports model changes, generate and commit the migration before applying it:

```bash
python manage.py makemigrations roznamcha
python manage.py migrate
```

For production, configure private object storage and restrict access to uploaded register images. Do not expose scanned registers through public media hosting.
