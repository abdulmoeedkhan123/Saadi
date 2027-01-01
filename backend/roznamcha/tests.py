import json
import shutil
import tempfile
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from roznamcha.models import OCRDraftRow, RegisterScan


class RoznamchaScanApiTests(TestCase):
    def setUp(self):
        self._media_dir = tempfile.mkdtemp(prefix="saadi-roznamcha-test-")
        self._media_override = override_settings(MEDIA_ROOT=self._media_dir)
        self._media_override.enable()
        self.addCleanup(self._media_override.disable)
        self.addCleanup(shutil.rmtree, self._media_dir, True)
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


    @patch(
        "roznamcha.api.extract_register_page"
    )
    def test_process_scan_classifies_page_and_creates_review_drafts(self, mock_extract):
        scan = RegisterScan.objects.create(
            original_file=SimpleUploadedFile("page.jpg", b"fake-image-bytes"),
            original_filename="page.jpg",
            uploaded_by=self.manager,
        )
        mock_extract.return_value = {
            "page_type": "expense",
            "register_date": "2026-12-24",
            "raw_text": "ڈیزل 2500",
            "rows": [{
                "transaction_date": "2026-12-24",
                "entry_type": "expense",
                "description_ur": "ڈیزل",
                "description_en": "Diesel",
                "amount": "2500",
                "raw_text": "ڈیزل 2500",
                "confidence": 0.82,
            }],
        }
        response = self.client.post(f"/api/v1/roznamcha/scans/{scan.pk}/process/")
        self.assertEqual(response.status_code, 200)
        scan.refresh_from_db()
        row = scan.draft_rows.get()
        self.assertEqual(scan.detected_page_type, "expense")
        self.assertEqual(scan.page_type, "expense")
        self.assertEqual(scan.status, RegisterScan.Status.REVIEW)
        self.assertEqual(row.amount, 2500)
        self.assertEqual(row.status, OCRDraftRow.Status.NEEDS_REVIEW)

    @patch(
        "roznamcha.api.extract_register_page"
    )
    def test_process_scan_preserves_manual_page_type_override(self, mock_extract):
        scan = RegisterScan.objects.create(
            original_file=SimpleUploadedFile("page.jpg", b"fake-image-bytes"),
            original_filename="page.jpg",
            page_type="income",
            uploaded_by=self.manager,
        )
        mock_extract.return_value = {
            "page_type": "expense", "register_date": None,
            "raw_text": "", "rows": [],
        }
        response = self.client.post(f"/api/v1/roznamcha/scans/{scan.pk}/process/")
        self.assertEqual(response.status_code, 200)
        scan.refresh_from_db()
        self.assertEqual(scan.detected_page_type, "expense")
        self.assertEqual(scan.page_type, "income")

    def test_worker_cannot_process_scans(self):
        worker = get_user_model().objects.create_user(username="roz-worker", password="test")
        self.client.force_login(worker)
        response = self.client.post("/api/v1/roznamcha/scans/00000000-0000-0000-0000-000000000000/process/")
        self.assertEqual(response.status_code, 403)


    def test_accepted_expense_row_posts_to_expense_and_cashbook_once(self):
        from core.models import CashbookAccount, CashbookEntry, Expense

        account = CashbookAccount.objects.create(name="Main cash")
        CashbookEntry.objects.create(
            account=account,
            entry_type=CashbookEntry.EntryType.OPENING,
            amount="5000",
            category="opening_balance",
            description="Opening balance",
        )
        scan = RegisterScan.objects.create(
            original_file=SimpleUploadedFile("page.jpg", b"fake-image-bytes"),
            original_filename="page.jpg",
            uploaded_by=self.manager,
        )
        row = OCRDraftRow.objects.create(
            scan=scan, row_number=1, transaction_date="2026-12-24",
            entry_type=OCRDraftRow.EntryType.EXPENSE,
            description_ur="ڈیزل", description_en="Diesel", amount="2500",
            status=OCRDraftRow.Status.ACCEPTED,
        )
        response = self.client.post(
            f"/api/v1/roznamcha/draft-rows/{row.pk}/post/",
            data=json.dumps({"account_id": account.pk, "paid_amount": "1000"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201)
        row.refresh_from_db()
        self.assertIsNotNone(row.posted_at)
        expense = Expense.objects.get(pk=row.posted_expense_id)
        payment = CashbookEntry.objects.get(pk=row.posted_cashbook_entry_id)
        self.assertEqual(expense.amount, 2500)
        self.assertEqual(expense.amount_due, 1500)
        self.assertEqual(payment.amount, 1000)
        self.assertEqual(payment.expense_id, expense.pk)
        self.assertEqual(payment.account_id, account.pk)
        accounts = self.client.get("/api/v1/cashbook/accounts/").json()["results"]
        account_data = next(item for item in accounts if item["id"] == account.pk)
        self.assertEqual(account_data["balance"], "4000.00")

        duplicate = self.client.post(
            f"/api/v1/roznamcha/draft-rows/{row.pk}/post/",
            data=json.dumps({"account_id": account.pk, "paid_amount": "100"}),
            content_type="application/json",
        )
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(Expense.objects.filter(pk=expense.pk).count(), 1)
        self.assertEqual(CashbookEntry.objects.filter(expense_id=expense.pk).count(), 1)

    def test_accepted_income_row_posts_to_selected_cashbook_account(self):
        from core.models import CashbookAccount, CashbookEntry

        receiving_account = CashbookAccount.objects.create(name="Income cash")
        other_account = CashbookAccount.objects.create(name="Other cash")
        scan = RegisterScan.objects.create(
            original_file=SimpleUploadedFile("page.jpg", b"fake-image-bytes"),
            original_filename="page.jpg",
            uploaded_by=self.manager,
        )
        row = OCRDraftRow.objects.create(
            scan=scan, row_number=1, transaction_date="2026-12-24",
            entry_type=OCRDraftRow.EntryType.INCOME,
            description_ur="دودھ", description_en="Milk", amount="850",
            status=OCRDraftRow.Status.ACCEPTED,
        )
        response = self.client.post(
            f"/api/v1/roznamcha/draft-rows/{row.pk}/post/",
            data=json.dumps({"account_id": receiving_account.pk, "category": "milk_sale"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201)
        row.refresh_from_db()
        entry = CashbookEntry.objects.get(pk=row.posted_cashbook_entry_id)
        self.assertEqual(entry.entry_type, CashbookEntry.EntryType.INFLOW)
        self.assertEqual(entry.account_id, receiving_account.pk)
        self.assertEqual(entry.amount, 850)
        self.assertIsNone(row.posted_expense_id)
        accounts = self.client.get("/api/v1/cashbook/accounts/").json()["results"]
        balances = {item["id"]: item["balance"] for item in accounts}
        self.assertEqual(balances[receiving_account.pk], "850.00")
        self.assertEqual(balances[other_account.pk], "0")

    def test_unaccepted_row_cannot_be_posted(self):
        scan = RegisterScan.objects.create(
            original_file=SimpleUploadedFile("page.jpg", b"fake-image-bytes"),
            original_filename="page.jpg",
            uploaded_by=self.manager,
        )
        row = OCRDraftRow.objects.create(
            scan=scan, row_number=1, transaction_date="2026-12-24",
            entry_type=OCRDraftRow.EntryType.EXPENSE,
            description_en="Diesel", amount="2500",
        )
        response = self.client.post(
            f"/api/v1/roznamcha/draft-rows/{row.pk}/post/",
            data=json.dumps({}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 409)

    def test_single_row_review_blocks_posted_rows_and_zero_amount(self):
        from django.utils import timezone

        scan = RegisterScan.objects.create(
            original_file=SimpleUploadedFile("page.jpg", b"fake-image-bytes"),
            original_filename="page.jpg",
            uploaded_by=self.manager,
        )
        zero_row = OCRDraftRow.objects.create(
            scan=scan, row_number=1, transaction_date="2026-12-24",
            entry_type=OCRDraftRow.EntryType.EXPENSE,
            description_en="Diesel", amount="0.00",
        )
        resp_zero = self.client.patch(
            f"/api/v1/roznamcha/draft-rows/{zero_row.pk}/review/",
            data=json.dumps({"status": "accepted"}),
            content_type="application/json",
        )
        self.assertEqual(resp_zero.status_code, 400)

        posted_row = OCRDraftRow.objects.create(
            scan=scan, row_number=2, transaction_date="2026-12-24",
            entry_type=OCRDraftRow.EntryType.EXPENSE,
            description_en="Diesel", amount="500.00",
            status=OCRDraftRow.Status.ACCEPTED,
            posted_at=timezone.now(),
        )
        resp_posted = self.client.patch(
            f"/api/v1/roznamcha/draft-rows/{posted_row.pk}/review/",
            data=json.dumps({"status": "rejected"}),
            content_type="application/json",
        )
        self.assertEqual(resp_posted.status_code, 409)
