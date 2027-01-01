import json
from django.core.files.uploadedfile import SimpleUploadedFile

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase


class ConsolidatedFinanceReportTests(TestCase):
    def setUp(self):
        self.manager = get_user_model().objects.create_user(
            username="finance-report-manager", password="test"
        )
        group, _ = Group.objects.get_or_create(name="Manager")
        self.manager.groups.add(group)
        self.client.force_login(self.manager)

    def test_empty_receivables_and_supplier_ledger(self):
        receivables = self.client.get("/api/v1/finance/receivables/")
        suppliers = self.client.get("/api/v1/finance/supplier-ledger/")
        self.assertEqual(receivables.status_code, 200)
        self.assertEqual(suppliers.status_code, 200)
        self.assertEqual(receivables.json()["totals"]["outstanding"], "0.00")
        self.assertEqual(suppliers.json()["totals"]["outstanding"], "0.00")

    def test_financial_report_and_csv_export(self):
        report = self.client.get("/api/v1/finance/report/")
        self.assertEqual(report.status_code, 200)
        self.assertEqual(report.json()["net_cash_movement"], "0.00")
        exported = self.client.get("/api/v1/finance/report/?format=csv")
        self.assertEqual(exported.status_code, 200)
        self.assertIn("text/csv", exported["Content-Type"])
        self.assertIn("customer_receivables", exported.content.decode("utf-8-sig"))

    def test_invalid_date_range_is_rejected(self):
        response = self.client.get(
            "/api/v1/finance/report/?from_date=2026-12-31&to_date=2026-12-01"
        )
        self.assertEqual(response.status_code, 400)

    def test_finance_endpoints_require_manager(self):
        worker = get_user_model().objects.create_user(
            username="finance-report-worker", password="test"
        )
        self.client.force_login(worker)
        for path in (
            "/api/v1/finance/receivables/",
            "/api/v1/finance/supplier-ledger/",
            "/api/v1/finance/report/",
        ):
            self.assertEqual(self.client.get(path).status_code, 403)

    def test_csv_import_is_preview_only_and_rejects_bad_rows(self):
        upload = SimpleUploadedFile(
            "roznamcha.csv",
            (
                "transaction_date,account,entry_type,amount,category,description_en,description_ur,reference\n"
                "not-a-date,Missing,inflow,100,sale,Milk,دودھ,REF-1\n"
            ).encode("utf-8"),
            content_type="text/csv",
        )
        response = self.client.post(
            "/api/v1/finance/cashbook/import-preview/",
            {"file": upload},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "preview_only")
        self.assertFalse(response.json()["results"][0]["valid"])
        self.assertEqual(response.json()["posted"], False)

    def test_csv_export_neutralizes_formula_injection(self):
        from core.finance_reports import _csv_safe

        self.assertEqual(_csv_safe("=SUM(A1:A2)"), "'=SUM(A1:A2)")
        self.assertEqual(_csv_safe("+cmd|' /C calc'!A0"), "'+cmd|' /C calc'!A0")
        self.assertEqual(_csv_safe("@foo"), "'@foo")
        self.assertEqual(_csv_safe("Normal text"), "Normal text")
