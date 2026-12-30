# Urdu Roznamcha OCR engine (provider pattern)

## Providers (current)

- `paddle` (PaddleOCR)
- `tesseract` (local Tesseract binary)
- `auto` (default): tries PaddleOCR, then falls back to Tesseract.

## Configure in Codespaces

Set provider selection and local OCR options:

```env
ROZNAMCHA_OCR_PROVIDER=auto
ROZNAMCHA_PADDLE_LANG=ar
ROZNAMCHA_TESSERACT_BINARY=tesseract
ROZNAMCHA_TESSERACT_LANG=urd+eng
ROZNAMCHA_TRANSLATE_PROVIDER=google
```

Install requirements:
```bash
cd backend
pip install -r requirements.txt
```

Install Tesseract + Urdu language pack in your environment:
```bash
sudo apt-get update
sudo apt-get install -y tesseract-ocr tesseract-ocr-urd
```

`ROZNAMCHA_OCR_MODEL` is intentionally kept for future cloud providers (OpenAI/Mistral/Google/Azure/AWS) so UI/config does not need redesign later.
For Urdu-to-English descriptions in extracted rows, the current local setup uses `deep-translator` with Google Translate (`ROZNAMCHA_TRANSLATE_PROVIDER=google`). Set to `none` to disable translation.

## Manual dictionary-first layer

The OCR pipeline now checks a curated dictionary before machine translation:

- File: `roznamcha/term_dictionary.json`
- Size: 500 Urdu farm terms (Kasur/Punjab practical usage focus)
- Matcher: `roznamcha/term_dictionary.py`

If a row description matches a dictionary term or alias, the pipeline uses:
- curated `term_en` translation
- curated `entry_type` (income/expense) when available

Unknown terms still pass through the translation/model layer.

## API

Upload a page:
`POST /api/v1/roznamcha/scans/` multipart fields: `file`, optional `page_type` (unknown/income/expense/mixed).

Run extraction:
`POST /api/v1/roznamcha/scans/<scan-uuid>/process/`

Inspect:
`GET /api/v1/roznamcha/scans/<scan-uuid>/`

Correct the page classification:
`PATCH /api/v1/roznamcha/scans/<scan-uuid>/` JSON `{"page_type":"expense"}`.

The detected classification is stored separately in `detected_page_type`; `page_type` is the effective classification and can be manually corrected. Extracted rows are always drafts with `needs_review` status. This endpoint does not create Expense, Purchase, CashbookEntry or payment records.

## Current limits

- OCR accepts JPG, PNG and WEBP. Although scan intake accepts PDF for archival, PDF extraction is not enabled yet.
- Processing is synchronous and intended for a small pilot, not high-volume batch work. Add a background worker before production-scale use.
- Confidence is passed through only when the provider supplies it (for example PaddleOCR line confidence).
- Handwriting extraction quality must be measured on a representative set of actual register pages. Human verification remains mandatory.
- `auto` mode may fail if neither provider is installed/configured; the API returns a clear setup error.
