import json
from datetime import date

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from roznamcha.models import OCRDraftRow, RegisterScan


class RoznamchaScanApiTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.manager = user_model.objects.create_user(username="roz-manager", password="test")
        group, _ = Group.objects.get_or_create(name="Manager")
        self.manager.groups.add(group)
        self.client.force_login(self.manager)

    def test_manager_can_upload_scan_and_choose_page_type(self):
        upload = SimpleUploadedFile("page.jpg", b"fake-image-bytes", content_type="image/jpeg")
        response = self.client.post(
            "/api/v1/roznamcha/scans/",
            {"file": upload, "page_type": "expense"},
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["page_type"], "expense")
        self.assertEqual(response.json()["status"], "ocr_pending")

    def test_unsupported_upload_is_rejected(self):
        upload = SimpleUploadedFile("page.exe", b"bad", content_type="application/octet-stream")
        response = self.client.post(
            "/api/v1/roznamcha/scans/",
            {"file": upload, "page_type": "unknown"},
        )
        self.assertEqual(response.status_code, 400)

    def test_draft_rows_require_manager_and_can_be_reviewed(self):
        scan = RegisterScan.objects.create(
            original_file=SimpleUploadedFile("page.jpg", b"fake-image-bytes"),
            original_filename="page.jpg",
            uploaded_by=self.manager,
        )
        response = self.client.post(
            f"/api/v1/roznamcha/scans/{scan.pk}/draft-rows/",
            data=json.dumps({"rows": [{
                "transaction_date": "2026-12-24",
                "entry_type": "expense",
                "description_ur": "ڈیزل",
                "amount": "2500",
                "raw_text": "ڈیزل 2500",
            }]}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201)
        row_id = response.json()["results"][0]["id"]
        response = self.client.patch(
            f"/api/v1/roznamcha/draft-rows/{row_id}/review/",
            data=json.dumps({"status": "accepted"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], OCRDraftRow.Status.ACCEPTED)
        self.assertEqual(OCRDraftRow.objects.get(pk=row_id).reviewed_by, self.manager)

    def test_acceptance_requires_complete_verified_fields(self):
        scan = RegisterScan.objects.create(
            original_file=SimpleUploadedFile("page.jpg", b"fake-image-bytes"),
            original_filename="page.jpg",
            uploaded_by=self.manager,
        )
        row = OCRDraftRow.objects.create(scan=scan, row_number=1)
        response = self.client.patch(
            f"/api/v1/roznamcha/draft-rows/{row.pk}/review/",
            data=json.dumps({"status": "accepted"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
