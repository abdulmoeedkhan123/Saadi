"""Provider-based Urdu Roznamcha extraction.

Current providers:
- PaddleOCR
- Tesseract OCR

The output is always draft-only and never posts finance transactions.
"""
import mimetypes
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from roznamcha.term_dictionary import lookup_term

_PADDLE_OCR_ENGINE = None
_NUMBER_PATTERN = re.compile(r"(?<!\d)(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)")
_DATE_PATTERN = re.compile(r"(?<!\d)(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?!\d)")
_EXPENSE_HINTS = ("خرچ", "اخراجات", "ادائیگی", "expense", "diesel", "fuel", "repair")
_INCOME_HINTS = ("آمدن", "وصولی", "فروخت", "income", "sale", "milk")
_HEADER_HINTS = ("کل", "total", "balance", "page", "تاریخ", "تفصیل", "رقم")
_TRANSLATION_CACHE = {}
_URDU_CHARS_RE = re.compile(r"[\u0600-\u06FF]")
_DIGIT_RE = re.compile(r"[0-9٠-٩۰-۹]")


def _validate_scan_image(scan):
    name = scan.original_filename.lower()
    content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
    if content_type == "application/pdf":
        raise ValueError("PDF OCR is not enabled in this OCR mode. Upload a JPG, PNG, or WEBP page image.")
    if content_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise ValueError("OCR supports JPG, PNG and WEBP images.")
    return content_type


def _line_entry_type(text):
    normalized = text.lower()
    has_income = any(token in normalized for token in _INCOME_HINTS)
    has_expense = any(token in normalized for token in _EXPENSE_HINTS)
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


def _extract_register_date(raw_text):
    match = _DATE_PATTERN.search(raw_text)
    if not match:
        return None
    year, month, day = match.groups()
    return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"


def _normalize_amount(amount_text):
    if not amount_text:
        return None
    normalized = amount_text.replace(",", "").strip()
    try:
        value = float(normalized)
    except ValueError:
        return None
    if value <= 0:
        return None
    return f"{value:.2f}"


def _extract_rows(lines, register_date, page_type, confidence_map=None):
    rows = []
    for line in lines:
        text = line.strip()
        if not text:
            continue
        lowered = text.lower()
        if any(hint in lowered for hint in _HEADER_HINTS):
            continue
        amount_match = _NUMBER_PATTERN.search(text)
        amount = _normalize_amount(amount_match.group(1) if amount_match else None)
        if not amount:
            continue
        description = text
        if amount_match:
            description = (text[:amount_match.start()] + text[amount_match.end():]).strip() or text
        mapped = lookup_term(description)
        line_type = _line_entry_type(text)
        if mapped and mapped.get("entry_type") in {"income", "expense"}:
            line_type = mapped["entry_type"]
        elif line_type == "unknown" and page_type in {"income", "expense"}:
            line_type = page_type
        description_en = mapped["term_en"] if mapped and mapped.get("term_en") else _translate_urdu_to_english(description)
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


def _translate_urdu_to_english(text):
    cleaned = (text or "").strip()
    if not cleaned:
        return ""
    cached = _TRANSLATION_CACHE.get(cleaned)
    if cached is not None:
        return cached
    provider = getattr(settings, "ROZNAMCHA_TRANSLATE_PROVIDER", "google").strip().lower()
    if provider in {"", "none", "off", "disabled"}:
        _TRANSLATION_CACHE[cleaned] = ""
        return ""
    if provider != "google":
        raise ImproperlyConfigured(
            "Unsupported ROZNAMCHA_TRANSLATE_PROVIDER. Use: google or none."
        )
    try:
        from deep_translator import GoogleTranslator  # pylint: disable=import-outside-toplevel
    except ImportError as error:
        raise ImproperlyConfigured(
            "deep-translator is not installed. Install with: pip install deep-translator"
        ) from error
    try:
        translated = GoogleTranslator(source="auto", target="en").translate(cleaned)
    except Exception:
        translated = cleaned
    _TRANSLATION_CACHE[cleaned] = translated
    return translated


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
    rows = _extract_rows(lines, register_date, page_type, confidence_map)
    return {
        "page_type": page_type,
        "register_date": register_date,
        "raw_text": raw_text,
        "rows": rows,
    }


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
            for psm in ("6", "4", "11"):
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
    rows = _extract_rows(lines, register_date, page_type)
    return {
        "page_type": page_type,
        "register_date": register_date,
        "raw_text": raw_text,
        "rows": rows,
    }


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
    original = Image.open(image_path)
    grayscale = ImageOps.autocontrast(original.convert("L"))
    thresholded = grayscale.point(lambda px: 255 if px > 150 else 0)
    base_variants = [grayscale, thresholded]
    for base in base_variants:
        upscaled = base.resize((base.width * 2, base.height * 2))
        for angle in (0, 90, 180, 270):
            candidate = upscaled if angle == 0 else upscaled.rotate(angle, expand=True)
            temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".png")
            temp_path = Path(temp_file.name)
            temp_file.close()
            candidate.save(temp_path, format="PNG")
            variants.append(str(temp_path))
    return variants


def _extract_with_provider(scan, provider):
    if provider == "paddle":
        return _extract_with_paddle(scan)
    if provider == "tesseract":
        return _extract_with_tesseract(scan)
    raise ImproperlyConfigured(
        "Unsupported ROZNAMCHA_OCR_PROVIDER. Use: auto, paddle, or tesseract."
    )


def extract_register_page(scan):
    _validate_scan_image(scan)
    provider = getattr(settings, "ROZNAMCHA_OCR_PROVIDER", "auto").strip().lower()
    if provider == "auto":
        errors = []
        for candidate in ("paddle", "tesseract"):
            try:
                return _extract_with_provider(scan, candidate)
            except (ImproperlyConfigured, ValueError) as error:
                errors.append(f"{candidate}: {error}")
        raise ImproperlyConfigured(
            "No OCR provider is available in auto mode. "
            + " | ".join(errors)
        )
    return _extract_with_provider(scan, provider)
