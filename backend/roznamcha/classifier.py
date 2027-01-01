"""Rule-based bilingual bucket classifier and page reconciliation for Roznamcha.

Maps handwritten/OCR Urdu, Roman-Urdu, and English register rows into:
- entry_type: income | expense | unknown
- register_bucket: roznamcha | stock | staff
- category: Expense.Category values (for expenses) or income category slugs
- department: Expense.Department values

Pure Python (no Django dependency) so it can be unit-tested offline and reused
by every OCR provider as well as API serialization and ledger posting.
"""
from decimal import Decimal, InvalidOperation
import re

from roznamcha.term_dictionary import lookup_term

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
    "٬": ",",
    "٫": ".",
    "\u0640": "",  # tatweel
})
_DIACRITICS_RE = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")
_SPACE_RE = re.compile(r"\s+")

# Valid Expense.Category and Expense.Department values from core.models
EXPENSE_CATEGORIES = {
    "labor",
    "fuel",
    "maintenance",
    "utilities",
    "transport",
    "admin",
    "veterinary",
    "other",
}
DEPARTMENTS = {
    "general",
    "agriculture",
    "silage",
    "livestock",
    "meat",
    "machinery",
}
BUCKETS = {"roznamcha", "stock", "staff"}

BUCKET_LABELS = {
    "roznamcha": ("Roznamcha", "روزنامچہ"),
    "stock": ("Stock", "اسٹاک"),
    "staff": ("Staff", "اسٹاف"),
}

# Ordered most-specific -> most-general.
# Tuple fields:
#   (rule_name, keywords, bucket, expense_category, income_category, department, default_entry_type, confidence)
_CLASSIFICATION_RULES = (
    # Staff / Labor / Advances (matches real register entries like چوکیدار، بیلدار، ڈرائیور)
    (
        "staff_payroll_role",
        (
            "چوکیدار", "بیلدار", "ڈرائیور", "ملازم", "مزدور", "مزدوری",
            "تنخواہ", "پیشگی", "ایڈوانس", "بونس", "اوور ٹائم", "اوورٹائم",
            "دیہاڑی", "ٹھیکیدار", "حاجری", "حاضری", "کھاتا ملازم",
            "chowkidar", "beldar", "driver", "salary", "wages", "wage",
            "labor", "labour", "advance", "bonus", "staff", "worker",
        ),
        "staff",
        "labor",
        "staff_recovery",
        "general",
        None,
        0.92,
    ),
    # Fuel (diesel/petrol)
    (
        "fuel",
        (
            "ڈیزل", "پیٹرول", "پٹرول", "تیل ڈیزل", "فیول", "سی این جی",
            "diesel", "petrol", "fuel", "cng",
        ),
        "roznamcha",
        "fuel",
        "other_income",
        "machinery",
        "expense",
        0.93,
    ),
    # Bulk stock indicators override fuel/input to stock bucket when checked below
    (
        "silage",
        (
            "سائلیج", "سلج", "سائلج", "توڑی", "توری", "بھوسہ",
            "silage", "bale", "bales", "turi", "bhusa",
        ),
        "stock",
        "other",
        "silage_sale",
        "silage",
        None,
        0.91,
    ),
    # Milk / dairy income
    (
        "milk_income",
        (
            "دودھ", "ملک", "دہی", "مکھن", "دیسی گھی",
            "milk", "dairy",
        ),
        "roznamcha",
        "other",
        "milk_sale",
        "livestock",
        "income",
        0.92,
    ),
    # Meat / processing
    (
        "meat",
        (
            "گوشت", "ذبح", "قربانی", "قیمہ", "بوٹی", "کلیجی", "کھال",
            "meat", "slaughter", "beef", "mutton", "carcass",
        ),
        "roznamcha",
        "other",
        "meat_sale",
        "meat",
        None,
        0.90,
    ),
    # Veterinary / Animal health
    (
        "veterinary",
        (
            "وٹنری", "ویٹرنری", "ویکسین", "ٹیکہ", "انجیکشن", "دوائی",
            "ڈاکٹر جانور", "علاج", "کیڑے مار دوا", "ڈاکٹر",
            "vet", "veterinary", "vaccine", "injection", "medicine", "doctor",
        ),
        "roznamcha",
        "veterinary",
        "other_income",
        "livestock",
        "expense",
        0.90,
    ),
    # Livestock animals & feed
    (
        "livestock_feed",
        (
            "ونڈا", "خل", "چوکر", "چارہ", "پٹھے", "دانا", "خوراک",
            "feed", "wanda", "khal", "fodder", "choker",
        ),
        "stock",
        "other",
        "other_income",
        "livestock",
        "expense",
        0.89,
    ),
    # Transport / vehicle rent (before generic livestock_animal so "55 جانور گاڑی کرایہ" -> transport)
    (
        "transport_rent",
        (
            "گاڑی کرایہ", "ٹرالی کرایہ", "ٹریکٹر کرایہ", "کرایہ", "بھاڑا",
            "لوڈنگ", "ان لوڈنگ", "باردانہ", "ٹرک", "مزدا", "شہزور", "ڈالا",
            "freight", "loading", "unloading", "rent", "transport", "truck",
            "trolley", "dalla",
        ),
        "roznamcha",
        "transport",
        "transport_income",
        "machinery",
        None,
        0.88,
    ),
    (
        "livestock_animal",
        (
            "جانور", "بھینس", "گائے", "بیل", "بچھڑا", "بچھیا", "بکرا", "بکری",
            "کٹا", "کٹی", "مویشی", "ڈنگر", "cattle", "buffalo", "cow", "calf",
            "bull", "goat", "sheep", "animal", "livestock",
        ),
        "roznamcha",
        "other",
        "livestock_sale",
        "livestock",
        None,
        0.84,
    ),
    # Utilities (before machinery_maintenance so "ٹیوب ویل" isn't shadowed by tyre "ٹیوب")
    (
        "utilities",
        (
            "ٹیوب ویل بجلی", "ٹیوب ویل", "بجلی", "واپڈا", "بل بجلی", "بجلی بل",
            "گیس", "پانی بل", "انٹرنیٹ", "موبائل بیلنس", "کارڈ", "فون بل",
            "electricity", "wapda", "tubewell", "tube well", "utility",
            "bill", "gas", "internet", "mobile",
        ),
        "roznamcha",
        "utilities",
        "other_income",
        "general",
        "expense",
        0.89,
    ),
    # Machinery repairs & maintenance (e.g. سیٹ بیلٹ, موبل آئل, پنچر)
    (
        "machinery_maintenance",
        (
            "سیٹ بیلٹ", "بیلٹ", "موبل آئل", "موبل", "گریس", "مرمت", "پنچر",
            "ویلڈنگ", "مکینک", "ورکشاپ", "سروس", "ٹائر", "ٹیوب", "بیٹری",
            "اسپئر", "سپئر", "پرزے", "فلٹر", "انجن", "گیئر", "موٹر سائیکل",
            "ٹریکٹر", "ریپر", "تھریشر", "روٹاویٹر", "ہل", "کلٹیویٹر",
            "repair", "maintenance", "belt", "engine oil", "oil", "grease",
            "tyre", "tire", "battery", "welding", "mechanic", "workshop",
            "service", "puncture", "spare", "filter", "motorcycle", "tractor",
            "harvester", "rotavator", "thresher",
        ),
        "roznamcha",
        "maintenance",
        "other_income",
        "machinery",
        "expense",
        0.88,
    ),
    # Agriculture inputs (stock)
    (
        "agriculture_stock",
        (
            "کھاد", "یوریا", "ڈی اے پی", "بیج", "سپرے", "کیڑے مار",
            "جڑی بوٹی", "پھپھوندی", "سلفر", "پوٹاش", "زنک", "نائٹرو",
            "گندم", "چاول", "مکئی", "کپاس", "گنا", "سرسوں", "برسیم",
            "fertilizer", "urea", "dap", "seed", "pesticide", "herbicide",
            "spray", "wheat", "rice", "maize", "corn", "cotton", "sugarcane",
        ),
        "stock",
        "other",
        "crop_sale",
        "agriculture",
        None,
        0.87,
    ),
    # Admin & farm overhead
    (
        "admin",
        (
            "اکاؤنٹ", "رجسٹر", "کاغذ", "فوٹو کاپی", "پرنٹ", "سٹیشنری",
            "چائے", "کھانا", "ناشتہ", "راشن", "مہمان", "چالان", "ٹیکس",
            "بینک", "کمیشن", "فیس", "کمیٹی",
            "admin", "office", "stationery", "register", "tea", "food",
            "ration", "bank", "tax", "fee", "commission", "committee",
        ),
        "roznamcha",
        "admin",
        "other_income",
        "general",
        "expense",
        0.83,
    ),
    # Generic receivables / credit recovery
    (
        "receivable_recovery",
        (
            "ادھار وصولی", "بقایا وصولی", "وصولی", "واپسی رقم", "جمع",
            "collection", "recovery", "received", "deposit",
        ),
        "roznamcha",
        "other",
        "farm_receipt",
        "general",
        "income",
        0.80,
    ),
)

_STOCK_PURCHASE_HINTS = (
    "خرید", "بوری", "بیگ", "بسته", "بستہ", "لیٹر", "ڈرم", "من", "کلو",
    "تھیلا", "پیکٹ", "کارٹن", "اسٹاک", "سٹاگ", "purchase", "bought",
    "bag", "bags", "drum", "liter", "litre", "kg", "maund", "stock",
)

_INCOME_HINTS = (
    "آمدن", "وصولی", "وصول", "فروخت", "سیل", "جمع", "کرایہ ملا",
    "income", "receipt", "sale", "sold", "received", "collection",
)
_EXPENSE_HINTS = (
    "خرچ", "خرچہ", "اخراجات", "ادائیگی", "ادا", "خرید", "بل", "تنخواہ",
    "expense", "paid", "payment", "purchase", "bought", "repair", "bill",
)

_TERM_DICT_CATEGORY_MAP = {
    "fuel": ("roznamcha", "fuel", "other_income", "machinery"),
    "machinery": ("roznamcha", "maintenance", "other_income", "machinery"),
    "staff": ("staff", "labor", "staff_recovery", "general"),
    "livestock": ("stock", "other", "livestock_sale", "livestock"),
    "crop": ("stock", "other", "crop_sale", "agriculture"),
    "utilities": ("roznamcha", "utilities", "other_income", "general"),
    "transport": ("roznamcha", "transport", "transport_income", "machinery"),
    "admin": ("roznamcha", "admin", "other_income", "general"),
    "silage": ("stock", "other", "silage_sale", "silage"),
    "finance": ("roznamcha", "other", "farm_receipt", "general"),
}


def normalize_urdu_text(value):
    """Normalize Arabic/Urdu letter variants, digits, diacritics, and spaces."""
    if not value:
        return ""
    text = str(value).translate(_ARABIC_DIGITS).translate(_CHAR_MAP)
    text = _DIACRITICS_RE.sub("", text)
    return _SPACE_RE.sub(" ", text).strip().lower()


def _phrase_matches(normalized_text, keyword):
    """Match a keyword/phrase on Unicode word boundaries so e.g. 'بیل' != 'بیلٹ'."""
    norm_kw = normalize_urdu_text(keyword)
    if not norm_kw:
        return False
    pattern = rf"(?<![\w\u0600-\u06FF]){re.escape(norm_kw)}(?![\w\u0600-\u06FF])"
    return re.search(pattern, normalized_text) is not None


def _infer_entry_type(normalized_text, hint=None):
    if hint in {"income", "expense"}:
        return hint
    has_income = any(_phrase_matches(normalized_text, tok) for tok in _INCOME_HINTS)
    has_expense = any(_phrase_matches(normalized_text, tok) for tok in _EXPENSE_HINTS)
    if has_income and not has_expense:
        return "income"
    if has_expense and not has_income:
        return "expense"
    return "unknown"


def _looks_like_stock_purchase(normalized_text):
    return any(_phrase_matches(normalized_text, tok) for tok in _STOCK_PURCHASE_HINTS)


def classify_entry(description_ur="", description_en="", raw_text="", entry_type_hint=None):
    """Classify a single Roznamcha row into entry type, register bucket, category, and department."""
    combined = normalize_urdu_text(f"{description_ur} {description_en} {raw_text}")
    resolved_type = _infer_entry_type(combined, hint=entry_type_hint)

    best_rule = None
    for rule in _CLASSIFICATION_RULES:
        _, keywords, *_ = rule
        if any(_phrase_matches(combined, kw) for kw in keywords):
            best_rule = rule
            break

    if best_rule is not None:
        rule_name, _, bucket, exp_cat, inc_cat, dept, rule_type, conf = best_rule
        if resolved_type == "unknown" and rule_type in {"income", "expense"}:
            resolved_type = rule_type
        # Promote fuel/input purchases with quantity/purchase hints into stock register
        if exp_cat == "fuel" and resolved_type != "income" and _looks_like_stock_purchase(combined):
            bucket = "stock"
        # Sales of silage/crops belong in roznamcha income rather than stock intake
        if bucket == "stock" and resolved_type == "income":
            bucket = "roznamcha"
        category = inc_cat if resolved_type == "income" else exp_cat
        return {
            "entry_type": resolved_type,
            "register_bucket": bucket,
            "category": category,
            "department": dept,
            "confidence": conf,
            "matched_rule": f"rule:{rule_name}",
            "bucket_label_en": BUCKET_LABELS[bucket][0],
            "bucket_label_ur": BUCKET_LABELS[bucket][1],
        }

    # Fall back to curated 500-term dictionary
    mapped = lookup_term(combined)
    if mapped:
        if resolved_type == "unknown" and mapped.get("entry_type") in {"income", "expense"}:
            resolved_type = mapped["entry_type"]
        dict_cat = mapped.get("category", "general")
        if dict_cat in _TERM_DICT_CATEGORY_MAP:
            bucket, exp_cat, inc_cat, dept = _TERM_DICT_CATEGORY_MAP[dict_cat]
            if bucket == "stock" and resolved_type == "income":
                bucket = "roznamcha"
            category = inc_cat if resolved_type == "income" else exp_cat
            return {
                "entry_type": resolved_type,
                "register_bucket": bucket,
                "category": category,
                "department": dept,
                "confidence": 0.78,
                "matched_rule": f"dict:{dict_cat}",
                "bucket_label_en": BUCKET_LABELS[bucket][0],
                "bucket_label_ur": BUCKET_LABELS[bucket][1],
            }
        # Term matched dictionary with category == 'general'; keep its entry_type
        category = "other_income" if resolved_type == "income" else "other"
        return {
            "entry_type": resolved_type,
            "register_bucket": "roznamcha",
            "category": category,
            "department": "general",
            "confidence": 0.55,
            "matched_rule": "dict:general",
            "bucket_label_en": BUCKET_LABELS["roznamcha"][0],
            "bucket_label_ur": BUCKET_LABELS["roznamcha"][1],
        }

    category = "other_income" if resolved_type == "income" else "other"
    return {
        "entry_type": resolved_type,
        "register_bucket": "roznamcha",
        "category": category,
        "department": "general",
        "confidence": 0.25,
        "matched_rule": "fallback",
        "bucket_label_en": BUCKET_LABELS["roznamcha"][0],
        "bucket_label_ur": BUCKET_LABELS["roznamcha"][1],
    }


def _to_decimal(value):
    if value in (None, ""):
        return None
    try:
        cleaned = str(value).translate(_ARABIC_DIGITS).replace(",", "").replace("٬", "").strip()
        number = Decimal(cleaned)
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def reconcile_page_summary(rows, summary=None, rounding_tolerance=Decimal("10.00")):
    """Cross-check extracted line items against handwritten BBF/total/closing summary.

    Matches real Roznamcha reconciliation blocks:
        opening_bbf + total_income - total_expense == closing_balance
        sum(income rows) == total_income
        sum(expense rows) == total_expense
    """
    summary = summary if isinstance(summary, dict) else {}
    income_sum = sum(
        (_to_decimal(r.get("amount")) or Decimal("0") for r in rows if r.get("entry_type") == "income"),
        Decimal("0.00"),
    ).quantize(Decimal("0.01"))
    expense_sum = sum(
        (_to_decimal(r.get("amount")) or Decimal("0") for r in rows if r.get("entry_type") == "expense"),
        Decimal("0.00"),
    ).quantize(Decimal("0.01"))

    opening_bbf = _to_decimal(summary.get("opening_bbf"))
    reported_income = _to_decimal(summary.get("total_income"))
    reported_expense = _to_decimal(summary.get("total_expense"))
    reported_closing = _to_decimal(summary.get("closing_balance"))

    discrepancies = []
    warnings = []

    def _compare(label, calculated, reported):
        if reported is None:
            return
        diff = (calculated - reported).quantize(Decimal("0.01"))
        if diff == 0:
            return
        if abs(diff) <= rounding_tolerance:
            warnings.append({
                "check": label,
                "calculated": str(calculated),
                "reported": str(reported),
                "difference": str(diff),
                "severity": "rounding",
            })
        else:
            discrepancies.append({
                "check": label,
                "calculated": str(calculated),
                "reported": str(reported),
                "difference": str(diff),
                "severity": "mismatch",
            })

    if reported_income is not None and any(r.get("entry_type") == "income" for r in rows):
        _compare("income_sum_vs_total", income_sum, reported_income.quantize(Decimal("0.01")))
    if reported_expense is not None and any(r.get("entry_type") == "expense" for r in rows):
        _compare("expense_sum_vs_total", expense_sum, reported_expense.quantize(Decimal("0.01")))

    expected_closing = None
    if opening_bbf is not None and reported_income is not None and reported_expense is not None:
        expected_closing = (opening_bbf + reported_income - reported_expense).quantize(Decimal("0.01"))
        if reported_closing is not None:
            _compare("summary_balance_equation", expected_closing, reported_closing.quantize(Decimal("0.01")))

    has_summary = any(v is not None for v in (opening_bbf, reported_income, reported_expense, reported_closing))
    return {
        "has_summary": has_summary,
        "income_sum": str(income_sum),
        "expense_sum": str(expense_sum),
        "opening_bbf": str(opening_bbf.quantize(Decimal("0.01"))) if opening_bbf is not None else None,
        "reported_income": str(reported_income.quantize(Decimal("0.01"))) if reported_income is not None else None,
        "reported_expense": str(reported_expense.quantize(Decimal("0.01"))) if reported_expense is not None else None,
        "reported_closing": str(reported_closing.quantize(Decimal("0.01"))) if reported_closing is not None else None,
        "expected_closing": str(expected_closing) if expected_closing is not None else None,
        "reconciled": has_summary and not discrepancies,
        "warnings": warnings,
        "discrepancies": discrepancies,
    }
