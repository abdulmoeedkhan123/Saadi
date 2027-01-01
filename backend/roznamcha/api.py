from decimal import Decimal, InvalidOperation
import json

from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils.dateparse import parse_date
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from roznamcha.classifier import classify_entry
from roznamcha.models import OCRDraftRow, RegisterScan
from roznamcha.ocr_engine import extract_register_page

MANAGER_GROUPS = {"Owner", "Manager"}
MAX_UPLOAD_BYTES = 15 * 1024 * 1024


def manager(user):
    return user.is_authenticated and (
        user.is_staff or user.is_superuser
        or user.groups.filter(name__in=MANAGER_GROUPS).exists()
    )


def denied(request):
    if not request.user.is_authenticated:
        return JsonResponse({"detail": "Authentication required."}, status=401)
    if not manager(request.user):
        return JsonResponse({"detail": "Owner or manager permission required."}, status=403)
    return None


def scan_data(scan):
    return {
        "id": str(scan.pk),
        "original_filename": scan.original_filename,
        "file_url": scan.original_file.url if scan.original_file else None,
        "page_type": scan.page_type,
        "detected_page_type": scan.detected_page_type,
        "register_date": scan.register_date.isoformat() if scan.register_date else None,
        "status": scan.status,
        "processing_note": scan.processing_note,
        "uploaded_by_id": scan.uploaded_by_id,
        "reviewed_by_id": scan.reviewed_by_id,
        "uploaded_at": scan.uploaded_at.isoformat(),
        "reviewed_at": scan.reviewed_at.isoformat() if scan.reviewed_at else None,
        "rows": [row_data(row) for row in scan.draft_rows.all()],
    }


def row_data(row):
    classification = classify_entry(
        description_ur=row.description_ur,
        description_en=row.description_en,
        raw_text=row.raw_text,
        entry_type_hint=row.entry_type if row.entry_type in {"income", "expense"} else None,
    )
    return {
        "id": str(row.pk),
        "row_number": row.row_number,
        "transaction_date": row.transaction_date.isoformat() if row.transaction_date else None,
        "entry_type": row.entry_type,
        "description_ur": row.description_ur,
        "description_en": row.description_en,
        "amount": str(row.amount) if row.amount is not None else None,
        "raw_text": row.raw_text,
        "confidence": str(row.confidence) if row.confidence is not None else None,
        "status": row.status,
        "reviewer_note": row.reviewer_note,
        "reviewed_by_id": row.reviewed_by_id,
        "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
        "posted_at": row.posted_at.isoformat() if row.posted_at else None,
        "posted_expense_id": row.posted_expense_id,
        "posted_cashbook_entry_id": row.posted_cashbook_entry_id,
        "status_label_en": row.get_status_display(),
        "entry_type_label_en": row.get_entry_type_display(),
        "status_label_ur": {
            OCRDraftRow.Status.NEEDS_REVIEW: "جائزہ درکار",
            OCRDraftRow.Status.ACCEPTED: "منظور شدہ",
            OCRDraftRow.Status.REJECTED: "مسترد",
        }.get(row.status, row.status),
        "entry_type_label_ur": {
            OCRDraftRow.EntryType.INCOME: "آمدن",
            OCRDraftRow.EntryType.EXPENSE: "اخراجات",
            OCRDraftRow.EntryType.UNKNOWN: "غیر درجہ بند",
        }.get(row.entry_type, row.entry_type),
        "register_bucket": classification["register_bucket"],
        "bucket_label_en": classification["bucket_label_en"],
        "bucket_label_ur": classification["bucket_label_ur"],
        "category": classification["category"],
        "department": classification["department"],
        "classification_confidence": classification["confidence"],
        "classification_rule": classification["matched_rule"],
    }


@require_http_methods(["GET", "POST"])
def scans(request):
    error = denied(request)
    if error:
        return error
    if request.method == "GET":
        records = RegisterScan.objects.prefetch_related("draft_rows")
        return JsonResponse({"results": [scan_data(scan) for scan in records[:200]]})

    upload = request.FILES.get("file")
    if upload is None:
        return JsonResponse({"errors": {"file": ["Upload a JPG, PNG, WEBP or PDF file."]}}, status=400)
    if upload.size > MAX_UPLOAD_BYTES:
        return JsonResponse({"errors": {"file": ["Maximum upload size is 15 MB."]}}, status=400)
    suffix = upload.name.rsplit(".", 1)[-1].lower() if "." in upload.name else ""
    if suffix not in {"jpg", "jpeg", "png", "webp", "pdf"}:
        return JsonResponse({"errors": {"file": ["Unsupported file type."]}}, status=400)

    page_type = request.POST.get("page_type", RegisterScan.PageType.UNKNOWN)
    if page_type not in RegisterScan.PageType.values:
        return JsonResponse({"errors": {"page_type": ["Choose unknown, income, expense or mixed."]}}, status=400)
    scan = RegisterScan.objects.create(
        original_file=upload,
        original_filename=upload.name[:255],
        page_type=page_type,
        uploaded_by=request.user,
        status=RegisterScan.Status.OCR_PENDING,
        processing_note="OCR provider is not configured yet. Original scan is safely queued for extraction.",
    )
    return JsonResponse(scan_data(scan), status=201)


@require_http_methods(["GET", "PATCH"])
def scan_detail(request, scan_id):
    error = denied(request)
    if error:
        return error
    try:
        scan = RegisterScan.objects.prefetch_related("draft_rows").get(pk=scan_id)
    except (RegisterScan.DoesNotExist, ValueError):
        return JsonResponse({"detail": "Not found."}, status=404)
    if request.method == "GET":
        return JsonResponse(scan_data(scan))

    import json
    try:
        payload = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"detail": "Invalid JSON."}, status=400)
    if not isinstance(payload, dict) or set(payload) - {"page_type", "register_date", "processing_note"}:
        return JsonResponse({"detail": "Only page_type, register_date and processing_note can be updated."}, status=400)
    if "page_type" in payload:
        if payload["page_type"] not in RegisterScan.PageType.values:
            return JsonResponse({"errors": {"page_type": ["Invalid page type."]}}, status=400)
        scan.page_type = payload["page_type"]
    if "register_date" in payload:
        from django.utils.dateparse import parse_date
        scan.register_date = parse_date(payload["register_date"]) if payload["register_date"] else None
        if payload["register_date"] and scan.register_date is None:
            return JsonResponse({"errors": {"register_date": ["Use YYYY-MM-DD."]}}, status=400)
    if "processing_note" in payload:
        scan.processing_note = str(payload["processing_note"])[:2000]
    scan.save()
    return JsonResponse(scan_data(scan))


@require_http_methods(["POST"])
def process_scan(request, scan_id):
    error = denied(request)
    if error:
        return error
    with transaction.atomic():
        try:
            scan = RegisterScan.objects.select_for_update().get(pk=scan_id)
        except (RegisterScan.DoesNotExist, ValueError):
            return JsonResponse({"detail": "Not found."}, status=404)
        if scan.status in {RegisterScan.Status.REVIEW, RegisterScan.Status.VERIFIED}:
            return JsonResponse({"detail": "This scan has already been processed."}, status=409)

        try:
            extracted = extract_register_page(scan)
        except ImproperlyConfigured as exc:
            scan.status = RegisterScan.Status.FAILED
            scan.processing_note = str(exc)[:2000]
            scan.save(update_fields=["status", "processing_note"])
            return JsonResponse({"detail": scan.processing_note}, status=503)
        except ValueError as exc:
            scan.status = RegisterScan.Status.FAILED
            scan.processing_note = str(exc)[:2000]
            scan.save(update_fields=["status", "processing_note"])
            return JsonResponse({"detail": scan.processing_note}, status=422)

        if not isinstance(extracted, dict):
            scan.status = RegisterScan.Status.FAILED
            scan.processing_note = "OCR provider returned invalid page data."
            scan.save(update_fields=["status", "processing_note"])
            return JsonResponse({"detail": scan.processing_note}, status=502)

        page_type = extracted.get("page_type")
        extracted_rows = extracted.get("rows")
        if page_type not in RegisterScan.PageType.values or not isinstance(extracted_rows, list):
            scan.status = RegisterScan.Status.FAILED
            scan.processing_note = "OCR provider returned invalid page data."
            scan.save(update_fields=["status", "processing_note"])
            return JsonResponse({"detail": scan.processing_note}, status=502)

        register_date_value = extracted.get("register_date")
        register_date = parse_date(register_date_value) if register_date_value else None
        if register_date_value and register_date is None:
            scan.status = RegisterScan.Status.FAILED
            scan.processing_note = "OCR provider returned an invalid register date."
            scan.save(update_fields=["status", "processing_note"])
            return JsonResponse({"detail": scan.processing_note}, status=502)

        draft_rows_to_create = []
        try:
            for index, item in enumerate(extracted_rows, start=1):
                if not isinstance(item, dict):
                    raise ValueError("OCR provider returned an invalid draft row.")
                entry_type = item.get("entry_type", OCRDraftRow.EntryType.UNKNOWN)
                if entry_type not in OCRDraftRow.EntryType.values:
                    raise ValueError("OCR provider returned an invalid entry type.")
                transaction_date_value = item.get("transaction_date")
                transaction_date = parse_date(transaction_date_value) if transaction_date_value else None
                if transaction_date_value and transaction_date is None:
                    raise ValueError("OCR provider returned an invalid transaction date.")
                amount_value = item.get("amount")
                confidence_value = item.get("confidence")
                amount = Decimal(str(amount_value)) if amount_value not in (None, "") else None
                confidence = Decimal(str(confidence_value)) if confidence_value not in (None, "") else None
                if (
                    amount is not None and amount < 0
                    or confidence is not None and not Decimal("0") <= confidence <= Decimal("1")
                ):
                    raise ValueError("OCR provider returned an invalid amount or confidence.")
                draft_rows_to_create.append(OCRDraftRow(
                    scan=scan,
                    row_number=index,
                    transaction_date=transaction_date,
                    entry_type=entry_type,
                    description_ur=item.get("description_ur", ""),
                    description_en=item.get("description_en", ""),
                    amount=amount,
                    raw_text=item.get("raw_text", ""),
                    confidence=confidence,
                ))
        except (InvalidOperation, ValueError) as exc:
            scan.status = RegisterScan.Status.FAILED
            scan.processing_note = str(exc)[:2000]
            scan.save(update_fields=["status", "processing_note"])
            return JsonResponse({"detail": scan.processing_note}, status=502)

        provider_label = extracted.get("provider") or "unknown"
        reconciliation = extracted.get("reconciliation") or {}
        note_parts = [f"Provider: {provider_label}"]
        if reconciliation.get("has_summary"):
            if reconciliation.get("reconciled"):
                if reconciliation.get("warnings"):
                    note_parts.append(
                        f"Reconciled with rounding diff ({len(reconciliation['warnings'])} warning)"
                    )
                else:
                    note_parts.append("Reconciled with page summary")
            else:
                issues = "; ".join(
                    f"{d['check']}: calc {d['calculated']} vs page {d['reported']}"
                    for d in reconciliation.get("discrepancies", [])
                )
                note_parts.append(f"Summary mismatch - {issues or 'verify totals'}")

        scan.detected_page_type = page_type
        if scan.page_type == RegisterScan.PageType.UNKNOWN:
            scan.page_type = page_type
        scan.register_date = register_date
        scan.ocr_text = extracted.get("raw_text", "")
        scan.status = RegisterScan.Status.REVIEW
        scan.processing_note = " | ".join(note_parts)[:2000]
        scan.save(update_fields=[
            "detected_page_type", "page_type", "register_date", "ocr_text",
            "status", "processing_note",
        ])
        OCRDraftRow.objects.bulk_create(draft_rows_to_create)

    payload = scan_data(scan)
    payload["reconciliation"] = reconciliation
    return JsonResponse(payload)


@require_http_methods(["GET", "POST"])
def draft_rows(request, scan_id):
    error = denied(request)
    if error:
        return error
    import json
    try:
        scan = RegisterScan.objects.get(pk=scan_id)
        if request.method == "GET":
            rows = scan.draft_rows.all()
            status = request.GET.get("status")
            if status:
                if status not in OCRDraftRow.Status.values:
                    return JsonResponse({"errors": {"status": ["Invalid status."]}}, status=400)
                rows = rows.filter(status=status)
            return JsonResponse({"results": [row_data(row) for row in rows]})
        payload = json.loads(request.body or b"{}")
    except (RegisterScan.DoesNotExist, ValueError, UnicodeDecodeError):
        return JsonResponse({"detail": "Scan not found or invalid JSON."}, status=400)
    rows = payload.get("rows") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not rows:
        return JsonResponse({"errors": {"rows": ["Provide at least one extracted draft row."]}}, status=400)
    created = []
    allowed = {"row_number", "transaction_date", "entry_type", "description_ur", "description_en", "amount", "raw_text", "confidence"}
    to_create = []
    for index, item in enumerate(rows, start=1):
        if not isinstance(item, dict):
            return JsonResponse({"errors": {"rows": ["Each row must be an object."]}}, status=400)
        if set(item) - allowed:
            return JsonResponse({"errors": {"rows": ["Unknown row fields."]}}, status=400)
        raw_date = item.get("transaction_date")
        date_value = parse_date(raw_date) if isinstance(raw_date, str) and raw_date else None
        if raw_date and date_value is None:
            return JsonResponse({"errors": {"rows": ["transaction_date must use YYYY-MM-DD."]}}, status=400)
        try:
            amount = Decimal(str(item["amount"])) if item.get("amount") not in (None, "") else None
            confidence = Decimal(str(item["confidence"])) if item.get("confidence") not in (None, "") else None
        except InvalidOperation:
            return JsonResponse({"errors": {"rows": ["Amount and confidence must be numeric."]}}, status=400)
        entry_type = item.get("entry_type", OCRDraftRow.EntryType.UNKNOWN)
        if entry_type not in OCRDraftRow.EntryType.values or (amount is not None and amount < 0) or (confidence is not None and not Decimal("0") <= confidence <= Decimal("1")):
            return JsonResponse({"errors": {"rows": ["Invalid entry type, amount or confidence."]}}, status=400)
        to_create.append(OCRDraftRow(
            scan=scan, row_number=item.get("row_number", index),
            transaction_date=date_value, entry_type=entry_type,
            description_ur=item.get("description_ur", ""),
            description_en=item.get("description_en", ""),
            amount=amount, raw_text=item.get("raw_text", ""),
            confidence=confidence,
        ))
    try:
        with transaction.atomic():
            for row in to_create:
                row.save()
                created.append(row_data(row))
            scan.status = RegisterScan.Status.REVIEW
            scan.save(update_fields=["status"])
    except IntegrityError:
        return JsonResponse({"detail": "Duplicate row number for this scan."}, status=409)
    return JsonResponse({"results": created}, status=201)


@require_http_methods(["PATCH"])
def review_row(request, row_id):
    error = denied(request)
    if error:
        return error
    try:
        payload = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"detail": "Invalid JSON."}, status=400)
    allowed = {"transaction_date", "entry_type", "description_ur", "description_en", "amount", "status", "reviewer_note"}
    if not isinstance(payload, dict) or set(payload) - allowed:
        return JsonResponse({"detail": "Unknown review fields."}, status=400)
    with transaction.atomic():
        try:
            row = OCRDraftRow.objects.select_for_update().select_related("scan").get(pk=row_id)
        except (OCRDraftRow.DoesNotExist, ValueError):
            return JsonResponse({"detail": "Not found."}, status=404)
        if row.posted_at:
            return JsonResponse({"detail": "Posted rows cannot be reviewed again."}, status=409)
        if "transaction_date" in payload:
            row.transaction_date = parse_date(payload["transaction_date"]) if payload["transaction_date"] else None
            if payload["transaction_date"] and row.transaction_date is None:
                return JsonResponse({"errors": {"transaction_date": ["Use YYYY-MM-DD."]}}, status=400)
        if "entry_type" in payload:
            if payload["entry_type"] not in OCRDraftRow.EntryType.values:
                return JsonResponse({"errors": {"entry_type": ["Invalid type."]}}, status=400)
            row.entry_type = payload["entry_type"]
        for field in ("description_ur", "description_en", "reviewer_note"):
            if field in payload:
                setattr(row, field, str(payload[field]))
        if "amount" in payload:
            try:
                row.amount = Decimal(str(payload["amount"])) if payload["amount"] not in (None, "") else None
            except InvalidOperation:
                return JsonResponse({"errors": {"amount": ["Amount must be numeric."]}}, status=400)
            if row.amount is not None and row.amount < 0:
                return JsonResponse({"errors": {"amount": ["Amount cannot be negative."]}}, status=400)
        status = payload.get("status", row.status)
        if status not in OCRDraftRow.Status.values:
            return JsonResponse({"errors": {"status": ["Invalid status."]}}, status=400)
        if status == OCRDraftRow.Status.ACCEPTED and (
            row.transaction_date is None
            or row.entry_type == OCRDraftRow.EntryType.UNKNOWN
            or not (row.description_ur or row.description_en)
            or row.amount is None
            or row.amount <= 0
        ):
            return JsonResponse({"detail": "Date, income/expense type, description and positive amount are required before accepting a row."}, status=400)
        row.status = status
        row.reviewed_by = request.user
        row.reviewed_at = timezone.now()
        row.save()
    return JsonResponse(row_data(row))


@require_http_methods(["POST"])
def post_draft_row(request, row_id):
    """Post a reviewed OCR row into the existing finance ledger exactly once."""
    error = denied(request)
    if error:
        return error
    import json
    from core.models import CashbookAccount, CashbookEntry, Expense

    try:
        row = OCRDraftRow.objects.select_related(
            "posted_expense", "posted_cashbook_entry"
        ).get(pk=row_id)
    except (OCRDraftRow.DoesNotExist, ValueError):
        return JsonResponse({"detail": "Not found."}, status=404)

    if row.status != OCRDraftRow.Status.ACCEPTED:
        return JsonResponse({"detail": "Only accepted OCR rows can be posted."}, status=409)
    if row.posted_at or row.posted_expense_id or row.posted_cashbook_entry_id:
        return JsonResponse({"detail": "This row has already been posted."}, status=409)
    if not row.transaction_date or row.amount is None or row.entry_type == OCRDraftRow.EntryType.UNKNOWN:
        return JsonResponse({"detail": "Date, amount and income/expense type are required."}, status=400)

    try:
        payload = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"detail": "Invalid JSON."}, status=400)
    if not isinstance(payload, dict) or set(payload) - {"account_id", "paid_amount", "category", "department", "reference"}:
        return JsonResponse({"detail": "Unknown posting fields."}, status=400)

    account = None
    if payload.get("account_id") is not None:
        try:
            account = CashbookAccount.objects.get(pk=int(payload["account_id"]), is_active=True)
        except (CashbookAccount.DoesNotExist, TypeError, ValueError):
            return JsonResponse({"errors": {"account_id": ["Active cashbook account not found."]}}, status=400)

    if row.entry_type == OCRDraftRow.EntryType.INCOME and account is None:
        return JsonResponse({"errors": {"account_id": ["Choose the account receiving this income."]}}, status=400)

    try:
        paid_amount = Decimal(str(payload.get("paid_amount", "0")))
    except (InvalidOperation, TypeError, ValueError):
        return JsonResponse({"errors": {"paid_amount": ["Enter a valid amount."]}}, status=400)
    if not paid_amount.is_finite() or paid_amount < 0 or paid_amount > row.amount:
        return JsonResponse({"errors": {"paid_amount": ["Paid amount must be between zero and the row amount."]}}, status=400)
    if paid_amount and account is None:
        return JsonResponse({"errors": {"account_id": ["Choose a cashbook account for the payment."]}}, status=400)

    with transaction.atomic():
        row = OCRDraftRow.objects.select_for_update().get(pk=row_id)
        if row.posted_at:
            return JsonResponse({"detail": "This row has already been posted."}, status=409)
        if row.status != OCRDraftRow.Status.ACCEPTED:
            return JsonResponse({"detail": "Only accepted OCR rows can be posted."}, status=409)
        classification = classify_entry(
            description_ur=row.description_ur,
            description_en=row.description_en,
            raw_text=row.raw_text,
            entry_type_hint=row.entry_type,
        )
        if row.entry_type == OCRDraftRow.EntryType.EXPENSE:
            default_category = (
                classification["category"]
                if classification["category"] in Expense.Category.values
                else Expense.Category.OTHER
            )
            default_department = (
                classification["department"]
                if classification["department"] in Expense.Department.values
                else Expense.Department.GENERAL
            )
            category = payload.get("category") or default_category
            department = payload.get("department") or default_department
            expense = Expense(
                expense_date=row.transaction_date,
                category=category,
                department=department,
                amount=row.amount,
                reference=payload.get("reference", f"ROZ-{row.pk}"),
                description=row.description_en or row.description_ur or row.raw_text,
                created_by=request.user,
            )
            try:
                expense.full_clean()
            except ValidationError as exc:
                return JsonResponse({"errors": exc.message_dict}, status=400)
            expense.save()
            row.posted_expense = expense
            if paid_amount:
                payment = CashbookEntry(
                    account=account,
                    entry_type=CashbookEntry.EntryType.OUTFLOW,
                    amount=paid_amount,
                    transaction_date=row.transaction_date,
                    category="expense_payment",
                    description=row.description_en or row.description_ur,
                    description_ur=row.description_ur,
                    reference=payload.get("reference", f"ROZ-{row.pk}"),
                    expense=expense,
                    created_by=request.user,
                )
                try:
                    payment.full_clean()
                except ValidationError as exc:
                    transaction.set_rollback(True)
                    return JsonResponse({"errors": exc.message_dict}, status=400)
                payment.save()
                row.posted_cashbook_entry = payment
        else:
            income = CashbookEntry(
                account=account,
                entry_type=CashbookEntry.EntryType.INFLOW,
                amount=row.amount,
                transaction_date=row.transaction_date,
                category=payload.get("category") or classification["category"] or "roznamcha_income",
                description=row.description_en or row.description_ur or row.raw_text,
                description_ur=row.description_ur,
                reference=payload.get("reference", f"ROZ-{row.pk}"),
                created_by=request.user,
            )
            try:
                income.full_clean()
            except ValidationError as exc:
                transaction.set_rollback(True)
                return JsonResponse({"errors": exc.message_dict}, status=400)
            income.save()
            row.posted_cashbook_entry = income
        row.posted_at = timezone.now()
        row.save(update_fields=["posted_expense", "posted_cashbook_entry", "posted_at"])

    return JsonResponse({
        "row_id": str(row.pk),
        "posted_at": row.posted_at.isoformat(),
        "expense_id": row.posted_expense_id,
        "cashbook_entry_id": row.posted_cashbook_entry_id,
    }, status=201)
