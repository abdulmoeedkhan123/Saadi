"""Provider-based Urdu Roznamcha OCR, bucket classification, and reconciliation.

Providers (in `auto` mode priority order):
1. gemini   - Google Gemini vision API (recommended for handwritten Urdu Nastaliq;
              uses stdlib urllib, requires GEMINI_API_KEY)
2. openai   - OpenAI vision API (recommended for handwritten Urdu Nastaliq;
              requires OPENAI_API_KEY)
3. paddle   - Local PaddleOCR (printed Arabic/Latin; weak on cursive Nastaliq)
4. tesseract - Local Tesseract binary (printed Urdu/English; weak on cursive Nastaliq)

Output is always draft-only and never posts finance transactions automatically.
"""
import base64
import json
import logging
import mimetypes
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from roznamcha.classifier import (
    classify_entry,
    normalize_urdu_text,
    reconcile_page_summary,
)
from roznamcha.term_dictionary import lookup_term

logger = logging.getLogger(__name__)

_PADDLE_OCR_ENGINE = None
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_NUMBER_PATTERN = re.compile(r"(?<!\d)(\d{1,3}(?:[,٬]\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)(?!\d)")
_ISO_DATE_PATTERN = re.compile(r"(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)")
_DMY_DATE_PATTERN = re.compile(r"(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})(?!\d)")
_EXPENSE_HINTS = ("خرچ", "خرچہ", "اخراجات", "ادائیگی", "تفصیل خرچ", "expense", "diesel", "fuel", "repair")
_INCOME_HINTS = ("آمدن", "وصولی", "فروخت", "تفصیل آمدن", "income", "sale", "milk")
_HEADER_HINTS = ("تفصیل آمدن", "تفصیل خرچ", "بابت ماہ", "روزنامچہ", "صفحہ", "پیسے", "روپے", "سمری", "page", "summary")
_SUMMARY_BBF_HINTS = ("bbf", "ب ب ف", "پچھلا بقایا", "opening balance")
_SUMMARY_INCOME_HINTS = ("کل وصول", "کل آمدن", "total income", "total receipts")
_SUMMARY_EXPENSE_HINTS = ("کل خرچ", "کل خرچہ", "خرچہ", "total expense", "total expenses")
_SUMMARY_CLOSING_HINTS = ("بقایا رقم", "بقایا", "closing balance", "balance")
_URDU_CHARS_RE = re.compile(r"[\u0600-\u06FF]")
_DIGIT_RE = re.compile(r"[0-9٠-٩۰-۹]")

_ROZNAMCHA_VISION_PROMPT = """You are an expert Urdu Nastaliq accountant digitizing handwritten Pakistani farm Roznamcha (daily cashbook) register photos.

IMPORTANT LAYOUT FACTS:
- Photos are often rotated 90, 180, or 270 degrees (e.g., two-page spreads photographed vertically). Read in the true upright orientation.
- A spread usually has TWO ruled ledger sides:
  - INCOME side header: "روزنامچہ ... فارم" and "تفصیل آمدن" -> entry_type = "income"
  - EXPENSE side header: "بابت ماہ ..." and "تفصیل خرچ" -> entry_type = "expense"
- Dates are commonly written vertically or at the top of a day block in DD-MM-YY format (for example "24-12-26" means "2026-12-24"). Convert to YYYY-MM-DD when clear; use null if uncertain.
- There are summary/reconciliation blocks labeled "سمری" with:
  - "BBF" -> opening_bbf
  - "کل وصول" -> total_income
  - "خرچہ" -> total_expense
  - "بقایا رقم" -> closing_balance
  DO NOT include summary/total lines inside `rows`; put them in `summary`.
- NEVER include a daily column total (an underlined number at the bottom of a day's column equal to the sum of the rows above it) as a transaction row.
- If a small expense line (for example "9800") is immediately followed on the opposite side or below by an indented sub-breakdown whose amounts add up to that exact number, include ONLY the itemized lines in `rows` (do NOT double-count both the parent total and its items).
- For `register_bucket`, use "stock" ONLY for bulk inventory purchases (bags of fertilizer/seed/feed, drums/bulk liters of diesel, silage bales). Small petty-cash fuel like motorcycle petrol ("پیٹرول موٹر سائیکل 500") MUST be "roznamcha".
- Do NOT invent or guess illegible words. Mark unclear words as "[unclear]".
- Preserve exact Urdu spelling in `description_ur`, and provide a faithful concise English translation in `description_en`.
- Keep amounts as plain decimal strings (e.g., "88000.00"). Skip blank lines and crossed-out lines.
- For each row, classify:
  - `register_bucket`: "staff" (salaries, advances, chowkidar/beldar/driver/worker), "stock" (buying feed, diesel drums, silage, fertilizer, seed, pesticide), or "roznamcha" (all other daily cash income/expenses).
  - `category`: for expenses one of [labor, fuel, maintenance, utilities, transport, admin, veterinary, other]; for income one of [milk_sale, silage_sale, meat_sale, transport_income, staff_recovery, farm_receipt, livestock_sale, crop_sale, other_income].
  - `department`: one of [general, agriculture, silage, livestock, meat, machinery].
- Output strict JSON matching the requested schema."""

_ROZNAMCHA_JSON_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "page_type": {
            "type": "string",
            "enum": ["unknown", "income", "expense", "mixed"],
        },
        "register_date": {"type": ["string", "null"]},
        "raw_text": {"type": "string"},
        "summary": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "opening_bbf": {"type": ["string", "null"]},
                "total_income": {"type": ["string", "null"]},
                "total_expense": {"type": ["string", "null"]},
                "closing_balance": {"type": ["string", "null"]},
            },
            "required": ["opening_bbf", "total_income", "total_expense", "closing_balance"],
        },
        "rows": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "transaction_date": {"type": ["string", "null"]},
                    "entry_type": {
                        "type": "string",
                        "enum": ["income", "expense", "unknown"],
                    },
                    "description_ur": {"type": "string"},
                    "description_en": {"type": "string"},
                    "amount": {"type": ["string", "null"]},
                    "raw_text": {"type": "string"},
                    "confidence": {"type": ["number", "null"]},
                    "register_bucket": {
                        "type": "string",
                        "enum": ["roznamcha", "stock", "staff"],
                    },
                    "category": {"type": "string"},
                    "department": {
                        "type": "string",
                        "enum": ["general", "agriculture", "silage", "livestock", "meat", "machinery"],
                    },
                },
                "required": [
                    "transaction_date",
                    "entry_type",
                    "description_ur",
                    "description_en",
                    "amount",
                    "raw_text",
                    "confidence",
                    "register_bucket",
                    "category",
                    "department",
                ],
            },
        },
    },
    "required": ["page_type", "register_date", "raw_text", "summary", "rows"],
}


_GEMINI_RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "page_type": {
            "type": "STRING",
            "enum": ["unknown", "income", "expense", "mixed"],
        },
        "register_date": {"type": "STRING", "nullable": True},
        "raw_text": {"type": "STRING"},
        "summary": {
            "type": "OBJECT",
            "properties": {
                "opening_bbf": {"type": "STRING", "nullable": True},
                "total_income": {"type": "STRING", "nullable": True},
                "total_expense": {"type": "STRING", "nullable": True},
                "closing_balance": {"type": "STRING", "nullable": True},
            },
            "required": ["opening_bbf", "total_income", "total_expense", "closing_balance"],
        },
        "rows": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "transaction_date": {"type": "STRING", "nullable": True},
                    "entry_type": {
                        "type": "STRING",
                        "enum": ["income", "expense", "unknown"],
                    },
                    "description_ur": {"type": "STRING"},
                    "description_en": {"type": "STRING"},
                    "amount": {"type": "STRING", "nullable": True},
                    "raw_text": {"type": "STRING"},
                    "confidence": {"type": "NUMBER", "nullable": True},
                    "register_bucket": {
                        "type": "STRING",
                        "enum": ["roznamcha", "stock", "staff"],
                    },
                    "category": {"type": "STRING"},
                    "department": {
                        "type": "STRING",
                        "enum": ["general", "agriculture", "silage", "livestock", "meat", "machinery"],
                    },
                },
                "required": [
                    "transaction_date",
                    "entry_type",
                    "description_ur",
                    "description_en",
                    "amount",
                    "raw_text",
                    "confidence",
                    "register_bucket",
                    "category",
                    "department",
                ],
            },
        },
    },
    "required": ["page_type", "register_date", "raw_text", "summary", "rows"],
}


def _validate_scan_image(scan):
    name = scan.original_filename.lower()
    content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
    if content_type == "application/pdf":
        raise ValueError("PDF OCR is not enabled in this OCR mode. Upload a JPG, PNG, or WEBP page image.")
    if content_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise ValueError("OCR supports JPG, PNG and WEBP images.")
    return content_type


def _normalize_digits(text):
    return (text or "").translate(_ARABIC_DIGITS)


def _line_entry_type(text):
    normalized = normalize_urdu_text(text)
    has_income = any(normalize_urdu_text(token) in normalized for token in _INCOME_HINTS)
    has_expense = any(normalize_urdu_text(token) in normalized for token in _EXPENSE_HINTS)
    if has_income and has_expense:
        return "unknown"
    if has_income:
        return "income"
    if has_expense:
        return "expense"
    return "unknown"


def _infer_page_type(lines):
    income_count = 0
    expense_count = 0
    for line in lines:
        line_type = _line_entry_type(line)
        if line_type == "income":
            income_count += 1
        elif line_type == "expense":
            expense_count += 1
    if income_count and expense_count:
        return "mixed"
    if income_count:
        return "income"
    if expense_count:
        return "expense"
    return "unknown"


def _valid_date_parts(year, month, day):
    return 1990 <= year <= 2100 and 1 <= month <= 12 and 1 <= day <= 31


def _extract_register_date(raw_text):
    """Extract ISO YYYY-MM-DD from either YYYY-MM-DD or Pakistani DD-MM-YY register dates."""
    normalized = _normalize_digits(raw_text)
    iso_match = _ISO_DATE_PATTERN.search(normalized)
    if iso_match:
        year, month, day = (int(part) for part in iso_match.groups())
        if _valid_date_parts(year, month, day):
            return f"{year:04d}-{month:02d}-{day:02d}"
    dmy_match = _DMY_DATE_PATTERN.search(normalized)
    if dmy_match:
        day, month, year = (int(part) for part in dmy_match.groups())
        if year < 100:
            year += 2000
        if _valid_date_parts(year, month, day):
            return f"{year:04d}-{month:02d}-{day:02d}"
    return None


def _normalize_amount(amount_text):
    if not amount_text:
        return None
    normalized = _normalize_digits(amount_text).replace(",", "").replace("٬", "").strip()
    try:
        value = float(normalized)
    except ValueError:
        return None
    if value <= 0:
        return None
    return f"{value:.2f}"


def _find_amount_match(text):
    """Strip inline dates (both ISO and DD-MM-YY) and pick the rightmost positive amount."""
    normalized = _normalize_digits(text)
    date_spans = [m.span() for m in _ISO_DATE_PATTERN.finditer(normalized)]
    date_spans.extend(m.span() for m in _DMY_DATE_PATTERN.finditer(normalized))
    candidates = [
        match
        for match in _NUMBER_PATTERN.finditer(normalized)
        if not any(start <= match.start() and match.end() <= end for start, end in date_spans)
    ]
    for match in reversed(candidates):
        amount = _normalize_amount(match.group(1))
        if amount:
            return match, amount
    return None, None


def _extract_summary_from_lines(lines):
    """Pull handwritten BBF / کل وصول / خرچہ / بقایا رقم lines out of OCR output."""
    summary = {
        "opening_bbf": None,
        "total_income": None,
        "total_expense": None,
        "closing_balance": None,
    }
    remaining = []
    for line in lines:
        text = line.strip()
        if not text:
            continue
        norm = normalize_urdu_text(text)
        _, amount = _find_amount_match(text)
        matched_summary = False
        if amount:
            if any(normalize_urdu_text(h) in norm for h in _SUMMARY_BBF_HINTS):
                summary["opening_bbf"] = amount
                matched_summary = True
            elif any(normalize_urdu_text(h) in norm for h in _SUMMARY_INCOME_HINTS):
                summary["total_income"] = amount
                matched_summary = True
            elif any(normalize_urdu_text(h) in norm for h in _SUMMARY_CLOSING_HINTS):
                summary["closing_balance"] = amount
                matched_summary = True
            elif any(normalize_urdu_text(h) in norm for h in _SUMMARY_EXPENSE_HINTS):
                summary["total_expense"] = amount
                matched_summary = True
        if not matched_summary:
            remaining.append(text)
    return summary, remaining


def _finalize_extracted_page(provider_name, page_type, register_date, raw_text, rows, summary=None):
    """Enrich every row with deterministic bucket classification and page reconciliation."""
    enriched_rows = []
    income_seen = False
    expense_seen = False
    for row in rows:
        desc_ur = str(row.get("description_ur", "") or "").strip()
        desc_en = str(row.get("description_en", "") or "").strip()
        raw_line = str(row.get("raw_text", "") or "").strip()
        hint = row.get("entry_type")
        if hint not in {"income", "expense"}:
            hint = page_type if page_type in {"income", "expense"} else None
        classification = classify_entry(
            description_ur=desc_ur,
            description_en=desc_en,
            raw_text=raw_line,
            entry_type_hint=hint,
        )
        entry_type = row.get("entry_type")
        if entry_type not in {"income", "expense"}:
            entry_type = classification["entry_type"]
        if entry_type == "income":
            income_seen = True
        elif entry_type == "expense":
            expense_seen = True

        row_date = row.get("transaction_date") or register_date
        if row_date:
            parsed = _extract_register_date(str(row_date))
            row_date = parsed or row_date

        if row.get("register_bucket") and classification["confidence"] < 0.80:
            bucket = row["register_bucket"]
        else:
            bucket = classification["register_bucket"]
        if row.get("category") and classification["confidence"] < 0.80:
            category = row["category"]
        else:
            category = classification["category"]
        if row.get("department") and classification["confidence"] < 0.80:
            department = row["department"]
        else:
            department = classification["department"]

        enriched_rows.append({
            "transaction_date": row_date,
            "entry_type": entry_type,
            "description_ur": desc_ur,
            "description_en": desc_en,
            "amount": _normalize_amount(str(row["amount"])) if row.get("amount") not in (None, "") else None,
            "raw_text": raw_line,
            "confidence": row.get("confidence"),
            "register_bucket": bucket,
            "category": category,
            "department": department,
            "classification": classification,
        })

    if page_type not in {"unknown", "income", "expense", "mixed"}:
        if income_seen and expense_seen:
            page_type = "mixed"
        elif income_seen:
            page_type = "income"
        elif expense_seen:
            page_type = "expense"
        else:
            page_type = "unknown"

    reconciliation = reconcile_page_summary(enriched_rows, summary)
    return {
        "provider": provider_name,
        "page_type": page_type,
        "register_date": register_date,
        "raw_text": raw_text,
        "summary": summary or {},
        "reconciliation": reconciliation,
        "rows": enriched_rows,
    }


def _extract_rows(lines, register_date, page_type, confidence_map=None):
    rows = []
    for line in lines:
        text = line.strip()
        if not text:
            continue
        norm = normalize_urdu_text(text)
        if any(normalize_urdu_text(hint) in norm for hint in _HEADER_HINTS):
            continue
        amount_match, amount = _find_amount_match(text)
        if not amount:
            continue
        normalized_line = _normalize_digits(text)
        description = (normalized_line[:amount_match.start()] + normalized_line[amount_match.end():]).strip() or text
        mapped = lookup_term(description)
        line_type = _line_entry_type(text)
        if mapped and mapped.get("entry_type") in {"income", "expense"}:
            line_type = mapped["entry_type"]
        elif line_type == "unknown" and page_type in {"income", "expense"}:
            line_type = page_type
        description_en = (
            mapped["term_en"]
            if mapped and mapped.get("term_en") and mapped["term_en"] != mapped["term_ur"]
            else _translate_urdu_to_english(description)
        )
        rows.append(
            {
                "transaction_date": register_date,
                "entry_type": line_type,
                "description_ur": description,
                "description_en": description_en,
                "amount": amount,
                "raw_text": text,
                "confidence": confidence_map.get(text) if confidence_map else None,
            }
        )
    return rows


@lru_cache(maxsize=2048)
def _cached_google_translate(cleaned):
    try:
        from deep_translator import GoogleTranslator  # pylint: disable=import-outside-toplevel
    except ImportError as error:
        raise ImproperlyConfigured(
            "deep-translator is not installed. Install with: pip install deep-translator"
        ) from error
    try:
        return GoogleTranslator(source="auto", target="en").translate(cleaned)
    except Exception:
        logger.warning("Urdu-to-English translation failed for OCR text.", exc_info=True)
        return cleaned


def _translate_urdu_to_english(text):
    cleaned = (text or "").strip()
    if not cleaned:
        return ""
    provider = getattr(settings, "ROZNAMCHA_TRANSLATE_PROVIDER", "google").strip().lower()
    if provider in {"", "none", "off", "disabled"}:
        return ""
    if provider != "google":
        raise ImproperlyConfigured(
            "Unsupported ROZNAMCHA_TRANSLATE_PROVIDER. Use: google or none."
        )
    return _cached_google_translate(cleaned)


def _read_scan_image_b64(scan):
    content_type = _validate_scan_image(scan)
    with scan.original_file.open("rb") as source:
        data = source.read()
    return content_type, base64.b64encode(data).decode("ascii")


def _extract_with_gemini(scan):
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise ImproperlyConfigured("GEMINI_API_KEY is not configured.")
    model = (
        getattr(settings, "ROZNAMCHA_OCR_MODEL", "").strip()
        or os.getenv("GEMINI_MODEL", "").strip()
        or "gemini-3.5-flash"
    )
    content_type, image_b64 = _read_scan_image_b64(scan)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {
        "contents": [
            {
                "parts": [
                    {"text": _ROZNAMCHA_VISION_PROMPT},
                    {"inline_data": {"mime_type": content_type, "data": image_b64}},
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0,
            "responseMimeType": "application/json",
            "responseSchema": _GEMINI_RESPONSE_SCHEMA,
        },
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")[:500]
        raise ValueError(f"Gemini OCR API returned HTTP {error.code}: {detail}") from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise ValueError(f"Gemini OCR API request failed: {error}") from error

    try:
        text = payload["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(text)
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise ValueError("Gemini OCR API returned an unexpected JSON response.") from error

    return _finalize_extracted_page(
        provider_name=f"gemini:{model}",
        page_type=parsed.get("page_type", "unknown"),
        register_date=_extract_register_date(parsed.get("register_date") or ""),
        raw_text=parsed.get("raw_text", ""),
        rows=parsed.get("rows", []),
        summary=parsed.get("summary", {}),
    )


def _extract_with_openai(scan):
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise ImproperlyConfigured("OPENAI_API_KEY is not configured.")
    try:
        from openai import OpenAI  # pylint: disable=import-outside-toplevel
    except ImportError as error:
        raise ImproperlyConfigured(
            "openai package is not installed. Install with: pip install openai"
        ) from error
    model = getattr(settings, "ROZNAMCHA_OCR_MODEL", "").strip() or "gpt-4o-mini"
    content_type, image_b64 = _read_scan_image_b64(scan)
    client = OpenAI(api_key=api_key)
    try:
        response = client.responses.create(
            model=model,
            temperature=0,
            input=[
                {
                    "role": "user",
                    "content": [
                        {"type": "input_text", "text": _ROZNAMCHA_VISION_PROMPT},
                        {"type": "input_image", "image_url": f"data:{content_type};base64,{image_b64}"},
                    ],
                }
            ],
            text={
                "format": {
                    "type": "json_schema",
                    "name": "roznamcha_page",
                    "schema": _ROZNAMCHA_JSON_SCHEMA,
                    "strict": True,
                }
            },
        )
    except Exception as error:
        raise ValueError(f"OpenAI OCR API request failed: {error}") from error
    try:
        parsed = json.loads(response.output_text)
    except (AttributeError, TypeError, ValueError) as error:
        raise ValueError("OpenAI OCR API returned invalid JSON.") from error
    return _finalize_extracted_page(
        provider_name=f"openai:{model}",
        page_type=parsed.get("page_type", "unknown"),
        register_date=_extract_register_date(parsed.get("register_date") or ""),
        raw_text=parsed.get("raw_text", ""),
        rows=parsed.get("rows", []),
        summary=parsed.get("summary", {}),
    )


def _load_paddle_engine():
    global _PADDLE_OCR_ENGINE
    if _PADDLE_OCR_ENGINE is not None:
        return _PADDLE_OCR_ENGINE
    try:
        from paddleocr import PaddleOCR  # pylint: disable=import-outside-toplevel
    except ImportError as error:
        raise ImproperlyConfigured(
            "PaddleOCR is not installed. Install with: pip install paddleocr"
        ) from error
    language = getattr(settings, "ROZNAMCHA_PADDLE_LANG", "ar").strip().lower()
    language_aliases = {
        "arabic": "ar",
        "urdu": "ar",
    }
    language = language_aliases.get(language, language)
    _PADDLE_OCR_ENGINE = PaddleOCR(use_angle_cls=True, lang=language)
    return _PADDLE_OCR_ENGINE


def _scan_local_path(scan):
    file_path = getattr(scan.original_file, "path", "")
    if file_path and os.path.exists(file_path):
        return file_path, None
    suffix = os.path.splitext(scan.original_filename)[1] or ".jpg"
    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    try:
        with scan.original_file.open("rb") as source:
            shutil.copyfileobj(source, temp_file)
    finally:
        temp_file.close()
    return temp_file.name, temp_file.name


def _extract_with_paddle(scan):
    ocr = _load_paddle_engine()
    image_path, temp_path = _scan_local_path(scan)
    try:
        result = ocr.ocr(image_path, cls=True)
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)
    lines = []
    confidence_map = {}
    for page in result or []:
        for item in page or []:
            if not isinstance(item, (list, tuple)) or len(item) < 2:
                continue
            text_data = item[1]
            if not isinstance(text_data, (list, tuple)) or not text_data:
                continue
            line_text = str(text_data[0]).strip()
            if not line_text:
                continue
            confidence = None
            if len(text_data) > 1:
                try:
                    confidence = round(float(text_data[1]), 4)
                except (TypeError, ValueError):
                    confidence = None
            lines.append(line_text)
            confidence_map[line_text] = confidence
    raw_text = "\n".join(lines)
    register_date = _extract_register_date(raw_text)
    page_type = _infer_page_type(lines)
    summary, content_lines = _extract_summary_from_lines(lines)
    rows = _extract_rows(content_lines, register_date, page_type, confidence_map)
    return _finalize_extracted_page("paddle", page_type, register_date, raw_text, rows, summary)


def _extract_with_tesseract(scan):
    binary = getattr(settings, "ROZNAMCHA_TESSERACT_BINARY", "tesseract")
    language = getattr(settings, "ROZNAMCHA_TESSERACT_LANG", "urd+eng")
    image_path, temp_path = _scan_local_path(scan)
    generated_variants = []
    try:
        generated_variants = _build_tesseract_variants(image_path)
        best_text = ""
        best_score = float("-inf")
        for variant_path in generated_variants:
            for psm in ("6", "11"):
                text, stderr, returncode = _run_tesseract(binary, language, variant_path, psm)
                if returncode != 0:
                    continue
                score = _score_ocr_text(text)
                if score > best_score:
                    best_score = score
                    best_text = text
        if not best_text.strip():
            _, stderr, returncode = _run_tesseract(binary, language, image_path, "6")
            if returncode != 0:
                raise ValueError(stderr.strip() or "Tesseract OCR failed.")
        raw_text = (best_text or "").strip()
    except FileNotFoundError as error:
        raise ImproperlyConfigured(
            "Tesseract binary is not installed. Install tesseract and Urdu language pack."
        ) from error
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)
        for candidate in generated_variants:
            if candidate != image_path and os.path.exists(candidate):
                os.unlink(candidate)
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    register_date = _extract_register_date(raw_text)
    page_type = _infer_page_type(lines)
    summary, content_lines = _extract_summary_from_lines(lines)
    rows = _extract_rows(content_lines, register_date, page_type)
    return _finalize_extracted_page("tesseract", page_type, register_date, raw_text, rows, summary)


def _run_tesseract(binary, language, image_path, psm):
    command = [
        binary,
        image_path,
        "stdout",
        "-l",
        language,
        "--oem",
        "1",
        "--psm",
        psm,
    ]
    result = subprocess.run(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        text=True,
    )
    return result.stdout, result.stderr, result.returncode


def _score_ocr_text(text):
    if not text:
        return float("-inf")
    urdu_chars = len(_URDU_CHARS_RE.findall(text))
    digits = len(_DIGIT_RE.findall(text))
    lines = len([line for line in text.splitlines() if line.strip()])
    return (urdu_chars * 3) + digits + (lines * 2)


def _build_tesseract_variants(image_path):
    variants = [image_path]
    try:
        from PIL import Image, ImageOps  # pylint: disable=import-outside-toplevel
    except ImportError as error:
        raise ImproperlyConfigured(
            "Pillow is required for OCR preprocessing. Install with: pip install Pillow"
        ) from error
    original = ImageOps.exif_transpose(Image.open(image_path))
    grayscale = ImageOps.autocontrast(original.convert("L"))
    thresholded = grayscale.point(lambda px: 255 if px > 150 else 0)
    base_variants = [grayscale, thresholded]
    created_temps = []
    try:
        for base in base_variants:
            upscaled = base.resize((base.width * 2, base.height * 2))
            for angle in (0, 90, 180, 270):
                candidate = upscaled if angle == 0 else upscaled.rotate(angle, expand=True)
                temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".png")
                temp_path = Path(temp_file.name)
                temp_file.close()
                created_temps.append(str(temp_path))
                candidate.save(temp_path, format="PNG")
                variants.append(str(temp_path))
    except Exception:
        for candidate in created_temps:
            if os.path.exists(candidate):
                os.unlink(candidate)
        raise
    return variants


def _extract_with_provider(scan, provider):
    if provider == "gemini":
        return _extract_with_gemini(scan)
    if provider == "openai":
        return _extract_with_openai(scan)
    if provider == "paddle":
        return _extract_with_paddle(scan)
    if provider == "tesseract":
        return _extract_with_tesseract(scan)
    raise ImproperlyConfigured(
        "Unsupported ROZNAMCHA_OCR_PROVIDER. Use: auto, gemini, openai, paddle, or tesseract."
    )


def extract_register_page(scan):
    _validate_scan_image(scan)
    provider = getattr(settings, "ROZNAMCHA_OCR_PROVIDER", "auto").strip().lower()
    if provider == "auto":
        errors = []
        for candidate in ("gemini", "openai", "paddle", "tesseract"):
            try:
                return _extract_with_provider(scan, candidate)
            except (ImproperlyConfigured, ValueError) as error:
                errors.append(f"{candidate}: {error}")
        raise ImproperlyConfigured(
            "No OCR provider is available in auto mode. "
            + " | ".join(errors)
        )
    return _extract_with_provider(scan, provider)
