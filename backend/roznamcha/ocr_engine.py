"""Vision-based Urdu Roznamcha extraction.

This adapter uses OpenAI's Responses API with image input and a strict JSON schema.
It deliberately creates draft candidates only; it never posts finance transactions.
"""
import base64
import json
import mimetypes
import os
from datetime import date
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from openai import OpenAI


OUTPUT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "page_type": {"type": "string", "enum": ["income", "expense", "mixed", "unknown"]},
        "register_date": {"type": ["string", "null"], "description": "ISO date YYYY-MM-DD when confidently readable; otherwise null."},
        "raw_text": {"type": "string"},
        "rows": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "transaction_date": {"type": ["string", "null"]},
                    "entry_type": {"type": "string", "enum": ["income", "expense", "unknown"]},
                    "description_ur": {"type": "string"},
                    "description_en": {"type": "string"},
                    "amount": {"type": ["string", "null"], "description": "Digits only decimal amount, no currency symbols; null if unclear."},
                    "raw_text": {"type": "string"},
                    "confidence": {"type": ["number", "null"], "description": "Estimated confidence from 0 to 1; null if not assessable."},
                },
                "required": ["transaction_date", "entry_type", "description_ur", "description_en", "amount", "raw_text", "confidence"],
            },
        },
    },
    "required": ["page_type", "register_date", "raw_text", "rows"],
}


def _image_payload(scan):
    name = scan.original_filename.lower()
    content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
    if content_type == "application/pdf":
        raise ValueError("PDF OCR is not enabled in this first engine release. Upload a JPG or PNG page image.")
    if content_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise ValueError("OCR supports JPG, PNG and WEBP images.")
    with scan.original_file.open("rb") as source:
        data = source.read()
    encoded = base64.b64encode(data).decode("ascii")
    return f"data:{content_type};base64,{encoded}"


def extract_register_page(scan):
    api_key = getattr(settings, "OPENAI_API_KEY", "") or os.getenv("OPENAI_API_KEY", "")
    if not api_key:
        raise ImproperlyConfigured("OPENAI_API_KEY is not configured in the Codespace environment.")
    model = getattr(settings, "ROZNAMCHA_OCR_MODEL", "gpt-4o-mini")
    image_url = _image_payload(scan)
    client = OpenAI(api_key=api_key, timeout=90.0, max_retries=2)
    response = client.responses.create(
        model=model,
        store=False,
        input=[
            {
                "role": "system",
                "content": [
                    {
                        "type": "input_text",
                        "text": (
                            "You extract handwritten Urdu Roznamcha accounting register pages. "
                            "The page may be rotated; read it in the correct orientation. "
                            "Detect whether this is an income page, expense page, mixed page, or unknown. "
                            "Read Urdu exactly as written; do not invent or silently normalize names. "
                            "Keep amounts as digit strings. Do not treat page totals, carried-forward balances, "
                            "or column headings as transaction rows. Extract only clearly separate individual "
                            "transactions. Preserve uncertain values as null and lower confidence. "
                            "Use ISO dates only when the date is unambiguous. For each row, classify income/expense "
                            "only when supported by the page context; otherwise use unknown. "
                            "Do not infer a payment amount from a total. Include both Urdu-script and English "
                            "description only when actually readable; do not fabricate translations."
                        ),
                    }
                ],
            },
            {
                "role": "user",
                "content": [
                    {"type": "input_text", "text": "Classify this register page and extract its transaction rows for human review."},
                    {"type": "input_image", "image_url": image_url, "detail": "high"},
                ],
            },
        ],
        text={
            "format": {
                "type": "json_schema",
                "name": "roznamcha_page_extraction",
                "strict": True,
                "schema": OUTPUT_SCHEMA,
            }
        },
    )
    if not response.output_text:
        raise ValueError("OCR provider returned no structured output.")
    result = json.loads(response.output_text)
    if result["page_type"] not in {"income", "expense", "mixed", "unknown"}:
        raise ValueError("OCR provider returned an invalid page classification.")
    return result
