import json
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from roznamcha.models import OCRDraftRow, RegisterScan


class RoznamchaBulkReviewTests(TestCase):
    def setUp(self):
        self._media_dir = tempfile.mkdtemp(prefix="saadi-bulk-review-test-")
        self._media_override = override_settings(MEDIA_ROOT=self._media_dir)
        self._media_override.enable()
        self.addCleanup(self._media_override.disable)
        self.addCleanup(shutil.rmtree, self._media_dir, True)
        self.manager = get_user_model().objects.create_user(
            username="bulk-review-manager", password="test"
        )
        group, _ = Group.objects.get_or_create(name="Manager")
        self.manager.groups.add(group)
        self.client.force_login(self.manager)
        self.scan = RegisterScan.objects.create(
            original_file=SimpleUploadedFile("review.jpg", b"image"),
            original_filename="review.jpg",
            uploaded_by=self.manager,
        )

    def test_bulk_accept_records_reviewer_and_urdu_labels(self):
        row = OCRDraftRow.objects.create(
            scan=self.scan,
            row_number=1,
            transaction_date="2026-12-29",
            entry_type=OCRDraftRow.EntryType.INCOME,
            description_ur="دودھ",
            amount="1200.00",
        )
        response = self.client.post(
            "/api/v1/roznamcha/draft-rows/bulk-review/",
            data=json.dumps({"row_ids": [str(row.pk)], "status": "accepted"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"][0]["status_label_ur"], "منظور شدہ")
        row.refresh_from_db()
        self.assertEqual(row.reviewed_by_id, self.manager.pk)
        self.assertIsNotNone(row.reviewed_at)

    def test_bulk_accept_rejects_incomplete_rows(self):
        row = OCRDraftRow.objects.create(scan=self.scan, row_number=1)
        response = self.client.post(
            "/api/v1/roznamcha/draft-rows/bulk-review/",
            data=json.dumps({"row_ids": [str(row.pk)], "status": "accepted"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        row.refresh_from_db()
        self.assertEqual(row.status, OCRDraftRow.Status.NEEDS_REVIEW)
