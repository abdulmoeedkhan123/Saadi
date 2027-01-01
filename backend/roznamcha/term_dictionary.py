import json
import re
from functools import lru_cache
from pathlib import Path


_NON_WORD_RE = re.compile(r"[^\w\u0600-\u06FF]+", re.UNICODE)
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_CHAR_MAP = str.maketrans({
    "ي": "ی",
    "ى": "ی",
    "ك": "ک",
    "ۃ": "ہ",
    "ة": "ہ",
    "أ": "ا",
    "إ": "ا",
    "آ": "ا",
    "ؤ": "و",
    "ئ": "ی",
    "\u0640": "",
})
_DIACRITICS_RE = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")


def _normalize(value):
    if not value:
        return ""
    translated = str(value).translate(_ARABIC_DIGITS).translate(_CHAR_MAP)
    translated = _DIACRITICS_RE.sub("", translated)
    cleaned = _NON_WORD_RE.sub(" ", translated).strip().lower()
    return " ".join(cleaned.split())


@lru_cache(maxsize=1)
def _load_dictionary():
    path = Path(__file__).with_name("term_dictionary.json")
    with path.open(encoding="utf-8") as source:
        rows = json.load(source)
    if not isinstance(rows, list):
        raise ValueError("term_dictionary.json must contain a list.")
    normalized_rows = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        term_ur = row.get("term_ur", "")
        term_en = row.get("term_en", "")
        entry_type = row.get("entry_type", "unknown")
        aliases = row.get("aliases", [])
        if not isinstance(aliases, list):
            aliases = []
        keys = {_normalize(term_ur)}
        keys.update(_normalize(alias) for alias in aliases)
        keys.discard("")
        normalized_rows.append(
            {
                "term_ur": term_ur,
                "term_en": term_en,
                "entry_type": entry_type if entry_type in {"income", "expense", "unknown"} else "unknown",
                "category": row.get("category", "general"),
                "keys": sorted(keys),
            }
        )
    return normalized_rows


def lookup_term(text):
    normalized_text = _normalize(text)
    if not normalized_text:
        return None
    best_match = None
    best_length = 0
    for row in _load_dictionary():
        for key in row["keys"]:
            if key and key in normalized_text and len(key) > best_length:
                best_length = len(key)
                best_match = {
                    "term_ur": row["term_ur"],
                    "term_en": row["term_en"],
                    "entry_type": row["entry_type"],
                    "category": row["category"],
                }
    return best_match


def dictionary_size():
    return len(_load_dictionary())
