import uuid
import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(
            name="RegisterScan",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("original_file", models.FileField(upload_to="roznamcha/scans/%Y/%m/", validators=[django.core.validators.FileExtensionValidator(["jpg", "jpeg", "png", "webp", "pdf"])])),
                ("original_filename", models.CharField(max_length=255)),
                ("page_type", models.CharField(choices=[("unknown", "Not classified"), ("income", "Income page"), ("expense", "Expense page"), ("mixed", "Mixed page")], default="unknown", max_length=10)),
                ("detected_page_type", models.CharField(choices=[("unknown", "Not classified"), ("income", "Income page"), ("expense", "Expense page"), ("mixed", "Mixed page")], default="unknown", max_length=10)),
                ("register_date", models.DateField(blank=True, null=True)),
                ("status", models.CharField(choices=[("uploaded", "Uploaded"), ("ocr_pending", "OCR pending"), ("review", "Ready for review"), ("verified", "Verified"), ("failed", "Processing failed")], default="uploaded", max_length=12)),
                ("ocr_text", models.TextField(blank=True)),
                ("processing_note", models.TextField(blank=True)),
                ("uploaded_at", models.DateTimeField(auto_now_add=True)),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("reviewed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="reviewed_roznamcha_scans", to=settings.AUTH_USER_MODEL)),
                ("uploaded_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="roznamcha_scans", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-uploaded_at"]},
        ),
        migrations.CreateModel(
            name="OCRDraftRow",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("row_number", models.PositiveIntegerField(default=1)),
                ("transaction_date", models.DateField(blank=True, null=True)),
                ("entry_type", models.CharField(choices=[("income", "Income"), ("expense", "Expense"), ("unknown", "Unclassified")], default="unknown", max_length=10)),
                ("description_ur", models.TextField(blank=True)),
                ("description_en", models.TextField(blank=True)),
                ("amount", models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                ("raw_text", models.TextField(blank=True)),
                ("confidence", models.DecimalField(blank=True, decimal_places=4, max_digits=5, null=True)),
                ("status", models.CharField(choices=[("needs_review", "Needs review"), ("accepted", "Accepted"), ("rejected", "Rejected")], default="needs_review", max_length=12)),
                ("reviewer_note", models.TextField(blank=True)),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("reviewed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="reviewed_roznamcha_rows", to=settings.AUTH_USER_MODEL)),
                ("scan", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="draft_rows", to="roznamcha.registerscan")),
            ],
            options={"ordering": ["scan_id", "row_number", "created_at"]},
        ),
        migrations.AddConstraint(
            model_name="ocrdraftrow",
            constraint=models.UniqueConstraint(fields=("scan", "row_number"), name="unique_roznamcha_scan_row"),
        ),
    ]
