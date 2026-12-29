from django.urls import path

from roznamcha import api
from roznamcha import review_api

urlpatterns = [
    path("scans/", api.scans, name="roznamcha-scan-list"),
    path("scans/<uuid:scan_id>/", api.scan_detail, name="roznamcha-scan-detail"),
    path("scans/<uuid:scan_id>/process/", api.process_scan, name="roznamcha-scan-process"),
    path("scans/<uuid:scan_id>/draft-rows/", api.draft_rows, name="roznamcha-draft-row-list"),
    path("draft-rows/bulk-review/", review_api.bulk_review_rows, name="roznamcha-draft-row-bulk-review"),
    path("draft-rows/<uuid:row_id>/review/", api.review_row, name="roznamcha-draft-row-review"),
    path("draft-rows/<uuid:row_id>/post/", api.post_draft_row, name="roznamcha-draft-row-post"),
]
