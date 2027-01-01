import json

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.utils import timezone

from core.models import (
    CashbookAccount,
    Customer,
    Expense,
    InventoryItem,
    SilageBatch,
    SilageSale,
    SilageSaleLine,
    StockMovement,
)


class OwnerReportingTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.owner = user_model.objects.create_user(
            username="owner",
            password="test-password",
        )
        owner_group, _ = Group.objects.get_or_create(name="Owner")
        self.owner.groups.add(owner_group)
        self.manager = user_model.objects.create_user(
            username="manager",
            password="test-password",
        )
        self.client.force_login(self.owner)

    def post_json(self, path, data):
        return self.client.post(
            path,
            data=json.dumps(data),
            content_type="application/json",
        )

    def test_owner_only_and_custom_period_rules(self):
        response = self.client.get("/api/v1/reporting/cost-allocation-rules/?start_date=2027-01-10&end_date=2027-01-31")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["period"]["preset"], "custom")

        invalid = self.client.get("/api/v1/reporting/cost-allocation-rules/?start_date=2027-02-01&end_date=2027-01-31")
        self.assertEqual(invalid.status_code, 400)

        self.client.force_login(self.manager)
        denied = self.client.get("/api/v1/reporting/dashboard/")
        self.assertEqual(denied.status_code, 403)

    def test_period_profit_and_department_profit(self):
        today = timezone.localdate()
        Expense.objects.create(
            expense_date=today,
            category=Expense.Category.FUEL,
            department=Expense.Department.AGRICULTURE,
            amount="100.00",
        )
        batch_expense = Expense.objects.create(
            expense_date=today,
            category=Expense.Category.LABOR,
            department=Expense.Department.SILAGE,
            amount="50.00",
        )
        batch = SilageBatch.objects.create(
            batch_code="S-001",
            production_date=today,
            input_weight_kg="100.000",
            bale_count=10,
            bale_weight_kg="25.000",
            expense=batch_expense,
        )
        customer = Customer.objects.create(name_en="Alpha Customer")
        sale = SilageSale.objects.create(customer=customer, sale_date=today)
        SilageSaleLine.objects.create(
            sale=sale,
            batch=batch,
            bale_count=10,
            unit_price="30.00",
        )

        month = today.strftime("%Y-%m")
        response = self.client.get(f"/api/v1/reporting/period-profit/?month={month}")
        self.assertEqual(response.status_code, 200)
        summary = response.json()["summary"]
        self.assertEqual(summary["revenue"], "300.00")
        self.assertEqual(summary["direct_expenses"], "150.00")
        self.assertEqual(summary["total_cost"], "150.00")
        self.assertEqual(summary["profit"], "150.00")

        departments = response.json()["departments"]
        self.assertEqual(departments["agriculture"]["profit"], "-100.00")
        self.assertEqual(departments["silage"]["profit"], "250.00")

        department_response = self.client.get(f"/api/v1/reporting/departments/?month={month}")
        self.assertEqual(department_response.status_code, 200)

    def test_position_unit_economics_and_alerts(self):
        today = timezone.localdate()
        item = InventoryItem.objects.create(
            sku="TEST-FEED",
            name_en="Test Feed",
            category=InventoryItem.Category.FEED,
            unit="kg",
            reorder_level="10.000",
        )
        StockMovement.objects.create(
            item=item,
            movement_type=StockMovement.MovementType.OPENING,
            quantity="5.000",
        )

        batch_expense = Expense.objects.create(
            expense_date=today,
            category=Expense.Category.LABOR,
            department=Expense.Department.SILAGE,
            amount="500.00",
        )
        batch = SilageBatch.objects.create(
            batch_code="S-002",
            production_date=today,
            input_weight_kg="100.000",
            bale_count=20,
            bale_weight_kg="20.000",
            expense=batch_expense,
        )
        customer = Customer.objects.create(name_en="Beta Customer")
        sale = SilageSale.objects.create(customer=customer, sale_date=today)
        SilageSaleLine.objects.create(
            sale=sale,
            batch=batch,
            bale_count=5,
            unit_price="20.00",
        )

        account = CashbookAccount.objects.create(name="Main Cash")
        from core.models import CashbookEntry
        CashbookEntry.objects.create(
            account=account,
            entry_type=CashbookEntry.EntryType.OPENING,
            amount="1000.00",
            transaction_date=today,
        )

        position = self.client.get("/api/v1/reporting/position/")
        self.assertEqual(position.status_code, 200)
        self.assertEqual(position.json()["inventory"]["low_stock_count"], 1)
        self.assertEqual(position.json()["receivables"]["total"], "100.00")
        self.assertEqual(position.json()["payables"]["total"], "500.00")
        self.assertEqual(position.json()["cash"]["total"], "1000.00")

        economics = self.client.get("/api/v1/reporting/unit-economics/")
        self.assertEqual(economics.status_code, 200)
        row = economics.json()["silage_batches"][0]
        self.assertEqual(row["batch_code"], "S-002")
        self.assertEqual(row["revenue"], "100.00")
        self.assertEqual(row["profit"], "-400.00")

        alerts = self.client.get("/api/v1/reporting/alerts/")
        self.assertEqual(alerts.status_code, 200)
        types = {alert["type"] for alert in alerts.json()["alerts"]}
        self.assertIn("low_stock", types)
        self.assertIn("negative_margin", types)

        dashboard = self.client.get("/api/v1/reporting/dashboard/")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn("period_profit", dashboard.json())
