import json
import re
from functools import lru_cache
from pathlib import Path


_NON_WORD_RE = re.compile(r"[^\w\u0600-\u06FF]+", re.UNICODE)


def _normalize(value):
    if not value:
        return ""
    cleaned = _NON_WORD_RE.sub(" ", str(value)).strip().lower()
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
    for row in _load_dictionary():
        if any(key and key in normalized_text for key in row["keys"]):
            return {
                "term_ur": row["term_ur"],
                "term_en": row["term_en"],
                "entry_type": row["entry_type"],
                "category": row["category"],
            }
    return None


def dictionary_size():
    return len(_load_dictionary())
