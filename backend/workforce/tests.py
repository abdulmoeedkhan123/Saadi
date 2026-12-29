import json
from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from workforce.models import Attendance, Employee, EmployeeLedgerEntry, PayrollPeriod


class WorkforceApiTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.manager = User.objects.create_user(
            username="manager",
            password="test-password",
            is_staff=True,
        )
        self.worker_user = User.objects.create_user(
            username="worker",
            password="test-password",
        )
        self.employee = Employee.objects.create(
            employee_code="STF-001",
            name_en="Farm Worker",
            user=self.worker_user,
            agreed_pay="12000.00",
            joining_date=date(2026, 1, 1),
        )

    def post_json(self, path, data):
        return self.client.post(
            path,
            data=json.dumps(data),
            content_type="application/json",
        )

    def test_worker_can_check_in_and_out_with_gps(self):
        self.client.force_login(self.worker_user)
        response = self.post_json(
            "/api/v1/workforce/attendance/",
            {
                "action": "check_in",
                "latitude": "31.1704",
                "longitude": "72.7097",
                "accuracy_m": "12.5",
            },
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["check_in_location"]["accuracy_m"], "12.5")

        response = self.post_json(
            "/api/v1/workforce/attendance/",
            {
                "action": "check_out",
                "latitude": "31.1705",
                "longitude": "72.7098",
                "accuracy_m": "10",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(response.json()["check_out"])

        self.assertEqual(Attendance.objects.filter(employee=self.employee).count(), 1)

    def test_worker_cannot_check_in_twice(self):
        self.client.force_login(self.worker_user)
        payload = {"action": "check_in", "latitude": "31", "longitude": "72"}
        self.assertEqual(self.post_json("/api/v1/workforce/attendance/", payload).status_code, 201)
        self.assertEqual(self.post_json("/api/v1/workforce/attendance/", payload).status_code, 409)

    def test_worker_only_sees_own_attendance_and_ledger(self):
        other = Employee.objects.create(
            employee_code="STF-002",
            name_en="Other Worker",
            agreed_pay="10000",
            joining_date=date(2026, 1, 1),
        )
        Attendance.objects.create(employee=other, work_date=timezone.localdate())
        self.client.force_login(self.worker_user)

        response = self.client.get("/api/v1/workforce/attendance/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"], [])

        response = self.client.get("/api/v1/workforce/employee-ledger/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"], [])

    def test_only_manager_can_create_employee_and_ledger_entry(self):
        self.client.force_login(self.worker_user)
        response = self.post_json(
            "/api/v1/workforce/employees/",
            {
                "employee_code": "STF-003",
                "name_en": "Another Worker",
                "agreed_pay": "9000",
                "joining_date": "2026-01-01",
            },
        )
        self.assertEqual(response.status_code, 403)

        response = self.post_json(
            "/api/v1/workforce/employee-ledger/",
            {
                "employee_id": self.employee.pk,
                "balance_side": "employee_receivable",
                "effect": "increase",
                "entry_type": "advance",
                "amount": "1000",
            },
        )
        self.assertEqual(response.status_code, 403)

    def test_manager_can_create_employee_ledger_entries_in_both_directions(self):
        self.client.force_login(self.manager)
        for side in ("employee_receivable", "employee_payable"):
            response = self.post_json(
                "/api/v1/workforce/employee-ledger/",
                {
                    "employee_id": self.employee.pk,
                    "balance_side": side,
                    "effect": "increase",
                    "entry_type": "adjustment",
                    "amount": "250",
                    "description_en": "Opening balance",
                },
            )
            self.assertEqual(response.status_code, 201)
        self.assertEqual(EmployeeLedgerEntry.objects.filter(employee=self.employee).count(), 2)

    def test_ledger_entry_cannot_be_edited_or_deleted(self):
        entry = EmployeeLedgerEntry.objects.create(
            employee=self.employee,
            balance_side="employee_receivable",
            effect="increase",
            entry_type="advance",
            amount="100",
        )
        with self.assertRaises(Exception):
            entry.amount = 200
            entry.save()
        with self.assertRaises(Exception):
            entry.delete()

    def test_payroll_period_requires_thursday_pay_date(self):
        period = PayrollPeriod(
            start_date=date(2026, 12, 21),
            end_date=date(2026, 12, 27),
            pay_date=date(2026, 12, 31),
        )
        period.full_clean()
        period.save()
        invalid = PayrollPeriod(
            start_date=date(2026, 12, 21),
            end_date=date(2026, 12, 27),
            pay_date=date(2026, 12, 30),
        )
        with self.assertRaises(Exception):
            invalid.full_clean()
