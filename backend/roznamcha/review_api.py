import json

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from roznamcha.api import denied, row_data
from roznamcha.models import OCRDraftRow


@require_http_methods(["POST"])
def bulk_review_rows(request):
    error = denied(request)
    if error:
        return error
    try:
        payload = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"detail": "Invalid JSON."}, status=400)
    if not isinstance(payload, dict) or set(payload) - {"row_ids", "status", "reviewer_note"}:
        return JsonResponse({"detail": "Only row_ids, status and reviewer_note are accepted."}, status=400)
    row_ids = payload.get("row_ids")
    status = payload.get("status")
    if not isinstance(row_ids, list) or not row_ids or len(row_ids) > 200:
        return JsonResponse({"errors": {"row_ids": ["Provide between 1 and 200 row IDs."]}}, status=400)
    if len(set(row_ids)) != len(row_ids):
        return JsonResponse({"errors": {"row_ids": ["Duplicate row IDs are not allowed."]}}, status=400)
    if status not in {OCRDraftRow.Status.ACCEPTED, OCRDraftRow.Status.REJECTED}:
        return JsonResponse({"errors": {"status": ["Choose accepted or rejected."]}}, status=400)

    with transaction.atomic():
        rows = list(OCRDraftRow.objects.select_for_update().filter(pk__in=row_ids))
        if len(rows) != len(row_ids):
            return JsonResponse({"detail": "One or more draft rows were not found."}, status=404)
        if any(row.posted_at for row in rows):
            return JsonResponse({"detail": "Posted rows cannot be reviewed again."}, status=409)
        if status == OCRDraftRow.Status.ACCEPTED and any(
            row.transaction_date is None
            or row.entry_type == OCRDraftRow.EntryType.UNKNOWN
            or not (row.description_ur or row.description_en)
            or row.amount is None or row.amount <= 0
            for row in rows
        ):
            return JsonResponse({
                "detail": "Every accepted row needs a date, type, description and positive amount."
            }, status=400)
        now = timezone.now()
        for row in rows:
            row.status = status
            row.reviewer_note = str(payload.get("reviewer_note", row.reviewer_note))[:2000]
            row.reviewed_by = request.user
            row.reviewed_at = now
            row.save(update_fields=["status", "reviewer_note", "reviewed_by", "reviewed_at"])
    return JsonResponse({"results": [row_data(row) for row in rows]})
