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


## OCR engine update (initial provider adapter)

- Added an OpenAI Responses API vision adapter using image input and strict JSON Schema output.
- Default model: `gpt-4o-mini`; configurable with `ROZNAMCHA_OCR_MODEL`.
- Server-side credential: `OPENAI_API_KEY` environment variable only.
- Added `POST /api/v1/roznamcha/scans/<uuid>/process/` to classify a page and create review-only candidate rows.
- Automatic classification is stored in `detected_page_type`. A non-unknown `page_type` selected by a manager remains the effective manual override.
- Reprocessing is blocked after any row has been accepted.
- Added provider-mocked API tests for page classification, draft extraction, manual override and worker denial.

### Provider limitations

This first provider adapter processes JPG, PNG and WEBP. PDF files can be archived, but the OCR process endpoint currently returns a clear unsupported-format error for PDFs. Processing is synchronous; add a background job queue before large-scale batch processing. The provider must be evaluated on real register pages; model confidence is not a calibrated accuracy guarantee. Human review remains mandatory.

### Codespaces setup

Add `OPENAI_API_KEY` as a Codespaces secret and make it available to the repository Codespace. Never commit the key or paste it into source code. Then run:

```bash
cd backend
pip install -r requirements.txt
python manage.py check
python manage.py test roznamcha
```

After checks pass, upload a JPG/PNG page through the scan endpoint and call its `/process/` endpoint. The current project has API/admin foundations but does not yet include a dedicated browser upload/review screen.
