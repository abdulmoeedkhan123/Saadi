import json

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase

from core.models import CashbookEntry
from workforce.models import EmployeeLedgerEntry


class WorkforcePayrollApiTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(
            username="payroll-manager", password="test-password",
        )
        group, _ = Group.objects.get_or_create(name="Manager")
        user.groups.add(group)
        self.client.force_login(user)

        employee_response = self.post("/api/v1/workforce/employees/", {
            "employee_code": "EMP-PAY-01",
            "name_en": "Payroll Test Employee",
            "role": "Farm worker",
            "pay_type": "weekly",
            "agreed_pay": "700.00",
            "joining_date": "2026-01-01",
        })
        self.assertEqual(employee_response.status_code, 201, employee_response.content)
        self.employee_id = employee_response.json()["id"]

        account_response = self.post("/api/v1/cashbook/accounts/", {
            "name": "Payroll cash",
            "account_type": "cash",
            "opening_balance": "2000.00",
        })
        self.assertEqual(account_response.status_code, 201, account_response.content)
        self.account_id = account_response.json()["id"]

    def post(self, path, payload):
        return self.client.post(
            path, data=json.dumps(payload), content_type="application/json",
        )

    def test_payroll_period_draft_approval_partial_payments_and_close(self):
        period_response = self.post("/api/v1/workforce/payroll-periods/", {
            "start_date": "2026-12-21",
            "end_date": "2026-12-27",
            "pay_date": "2026-12-31",
        })
        self.assertEqual(period_response.status_code, 201, period_response.content)
        period_id = period_response.json()["id"]

        record_response = self.post(
            f"/api/v1/workforce/payroll-periods/{period_id}/records/",
            {
                "employee_id": self.employee_id,
                "payable_days": "6",
                "gross_pay": "700.00",
                "approved_deductions": "50.00",
                "bonus": "0.00",
            },
        )
        self.assertEqual(record_response.status_code, 201, record_response.content)
        record_id = record_response.json()["id"]
        self.assertEqual(record_response.json()["net_pay"], "650.00")

        premature_payment = self.post(
            f"/api/v1/workforce/payroll-records/{record_id}/payments/",
            {"account_id": self.account_id, "amount": "100.00"},
        )
        self.assertEqual(premature_payment.status_code, 409)

        approved = self.post(
            f"/api/v1/workforce/payroll-records/{record_id}/approve/",
            {},
        )
        self.assertEqual(approved.status_code, 200, approved.content)

        first_payment = self.post(
            f"/api/v1/workforce/payroll-records/{record_id}/payments/",
            {"account_id": self.account_id, "amount": "300.00", "reference": "PAY-01-A"},
        )
        self.assertEqual(first_payment.status_code, 201, first_payment.content)
        self.assertEqual(first_payment.json()["payroll"]["amount_due"], "350.00")

        premature_close = self.post(
            f"/api/v1/workforce/payroll-periods/{period_id}/close/",
            {},
        )
        self.assertEqual(premature_close.status_code, 409)

        final_payment = self.post(
            f"/api/v1/workforce/payroll-records/{record_id}/payments/",
            {"account_id": self.account_id, "amount": "350.00", "reference": "PAY-01-B"},
        )
        self.assertEqual(final_payment.status_code, 201, final_payment.content)
        self.assertEqual(final_payment.json()["payroll"]["status"], "paid")

        self.assertEqual(CashbookEntry.objects.filter(category="payroll").count(), 2)
        self.assertEqual(
            EmployeeLedgerEntry.objects.filter(
                employee_id=self.employee_id,
                entry_type=EmployeeLedgerEntry.EntryType.PAYMENT,
            ).count(),
            2,
        )
        closed = self.post(
            f"/api/v1/workforce/payroll-periods/{period_id}/close/",
            {},
        )
        self.assertEqual(closed.status_code, 200, closed.content)
        self.assertTrue(closed.json()["is_closed"])

    def test_payroll_period_rejects_non_thursday_pay_date(self):
        response = self.post("/api/v1/workforce/payroll-periods/", {
            "start_date": "2026-12-21",
            "end_date": "2026-12-27",
            "pay_date": "2026-12-30",
        })
        self.assertEqual(response.status_code, 400)
