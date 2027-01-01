import uuid

from django.conf import settings
from django.core.validators import FileExtensionValidator
from django.db import models
from django.utils import timezone


class RegisterScan(models.Model):
    class PageType(models.TextChoices):
        UNKNOWN = "unknown", "Not classified"
        INCOME = "income", "Income page"
        EXPENSE = "expense", "Expense page"
        MIXED = "mixed", "Mixed page"

    class Status(models.TextChoices):
        UPLOADED = "uploaded", "Uploaded"
        OCR_PENDING = "ocr_pending", "OCR pending"
        REVIEW = "review", "Ready for review"
        VERIFIED = "verified", "Verified"
        FAILED = "failed", "Processing failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    original_file = models.FileField(
        upload_to="roznamcha/scans/%Y/%m/",
        validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp", "pdf"])],
    )
    original_filename = models.CharField(max_length=255)
    page_type = models.CharField(
        max_length=10, choices=PageType.choices, default=PageType.UNKNOWN
    )
    detected_page_type = models.CharField(
        max_length=10, choices=PageType.choices, default=PageType.UNKNOWN
    )
    register_date = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.UPLOADED
    )
    ocr_text = models.TextField(blank=True)
    processing_note = models.TextField(blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, related_name="roznamcha_scans",
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="reviewed_roznamcha_scans",
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self):
        return f"Roznamcha scan {self.pk} ({self.page_type})"


class OCRDraftRow(models.Model):
    class EntryType(models.TextChoices):
        INCOME = "income", "Income"
        EXPENSE = "expense", "Expense"
        UNKNOWN = "unknown", "Unclassified"

    class Status(models.TextChoices):
        NEEDS_REVIEW = "needs_review", "Needs review"
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    scan = models.ForeignKey(
        RegisterScan, on_delete=models.CASCADE, related_name="draft_rows"
    )
    row_number = models.PositiveIntegerField(default=1)
    transaction_date = models.DateField(null=True, blank=True)
    entry_type = models.CharField(
        max_length=10, choices=EntryType.choices, default=EntryType.UNKNOWN
    )
    description_ur = models.TextField(blank=True)
    description_en = models.TextField(blank=True)
    amount = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True
    )
    raw_text = models.TextField(blank=True)
    confidence = models.DecimalField(
        max_digits=5, decimal_places=4, null=True, blank=True
    )
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.NEEDS_REVIEW
    )
    reviewer_note = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="reviewed_roznamcha_rows",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    posted_expense = models.ForeignKey(
        "core.Expense", on_delete=models.PROTECT, null=True, blank=True,
        related_name="roznamcha_draft_rows",
    )
    posted_cashbook_entry = models.ForeignKey(
        "core.CashbookEntry", on_delete=models.PROTECT, null=True, blank=True,
        related_name="roznamcha_draft_rows",
    )
    posted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["scan_id", "row_number", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["scan", "row_number"], name="unique_roznamcha_scan_row"
            ),
        ]

    def __str__(self):
        return f"{self.scan_id} row {self.row_number}"
