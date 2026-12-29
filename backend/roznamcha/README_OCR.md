# Urdu Roznamcha OCR engine (first release)

## Provider

The first adapter uses the OpenAI Responses API with image input and strict JSON Schema output. Model defaults to `gpt-4o-mini` and can be changed using `ROZNAMCHA_OCR_MODEL`. The API key is read from the server environment variable `OPENAI_API_KEY`; never commit it or send it to the browser.

## Configure in Codespaces

Add `OPENAI_API_KEY` as a Codespaces repository secret (or user secret) and make it available as an environment variable in the Codespace. Restart the terminal/server after adding it. Do not paste the key into chat or commit it to `.env`.

Optional:
```env
ROZNAMCHA_OCR_MODEL=gpt-4o-mini
```

Install requirements:
```bash
cd backend
pip install -r requirements.txt
```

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

- First release accepts JPG, PNG and WEBP for OCR. Although scan intake accepts PDF for archival, PDF extraction is not enabled yet.
- Processing is synchronous and intended for a small pilot, not high-volume batch work. Add a background worker before production-scale use.
- Confidence is a model estimate, not a calibrated probability.
- Handwriting extraction quality must be measured on a representative set of actual register pages. Human verification remains mandatory.
- Provider calls transmit the page image to the configured OpenAI API account. Obtain business approval for this data flow and review applicable data controls before uploading sensitive records.
