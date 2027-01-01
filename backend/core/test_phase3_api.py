import json

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase

from core.models import InventoryItem, StockMovement


class Phase3MeatApiTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(
            username="phase3-operator", password="test-password",
        )
        group, _ = Group.objects.get_or_create(name="Manager")
        user.groups.add(group)
        self.client.force_login(user)
        self.supplier = self.post("/api/v1/suppliers/", {"name_en": "Livestock supplier"}).json()
        self.customer = self.post("/api/v1/customers/", {"name_en": "Meat customer"}).json()
        self.account = self.post(
            "/api/v1/cashbook/accounts/",
            {"name": "Meat cash", "account_type": "cash", "opening_balance": "10000"},
        ).json()

    def post(self, path, payload):
        return self.client.post(
            path, data=json.dumps(payload), content_type="application/json",
        )

    def create_animal(self, tag="CATTLE-001"):
        response = self.post("/api/v1/livestock/animals/", {
            "tag_number": tag,
            "species": "cattle",
            "sex": "male",
            "supplier_id": self.supplier["id"],
            "purchase_price": "80000.00",
        })
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()

    def test_processing_batch_changes_animal_status_and_tracks_yield(self):
        animal = self.create_animal()
        response = self.post("/api/v1/meat/processing-batches/", {
            "batch_code": "MEAT-001",
            "animal_id": animal["id"],
            "live_weight_kg": "420.000",
            "carcass_weight_kg": "240.000",
            "meat_output_kg": "190.000",
            "byproduct_weight_kg": "40.000",
        })
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["meat_available_kg"], "190.000")
        animal_after = self.client.get("/api/v1/livestock/animals/").json()["results"]
        self.assertFalse(any(row["id"] == animal["id"] for row in animal_after))

    def test_processing_rejects_impossible_yield(self):
        animal = self.create_animal("CATTLE-002")
        cases = [
            ("carcass_weight_kg", "300", "301", "240", "0"),
            ("meat_output_kg", "300", "250", "251", "0"),
            ("byproduct_weight_kg", "300", "250", "240", "20"),
        ]
        for field, live, carcass, meat, byproduct in cases:
            with self.subTest(field=field):
                response = self.post("/api/v1/meat/processing-batches/", {
                    "batch_code": "MEAT-BAD",
                    "animal_id": animal["id"],
                    "live_weight_kg": live,
                    "carcass_weight_kg": carcass,
                    "meat_output_kg": meat,
                    "byproduct_weight_kg": byproduct,
                })
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json()["errors"])
        self.assertEqual(self.client.get("/api/v1/meat/processing-batches/").json()["results"], [])

    def test_meat_sale_enforces_available_weight_and_records_receipt(self):
        animal = self.create_animal("CATTLE-003")
        batch = self.post("/api/v1/meat/processing-batches/", {
            "batch_code": "MEAT-003",
            "animal_id": animal["id"],
            "live_weight_kg": "400",
            "carcass_weight_kg": "220",
            "meat_output_kg": "180",
            "byproduct_weight_kg": "30",
        }).json()
        sale = self.post("/api/v1/meat/sales/", {
            "customer_id": self.customer["id"],
            "lines": [{
                "batch_id": batch["id"],
                "quantity_kg": "50",
                "unit_price_per_kg": "1200",
            }],
        })
        self.assertEqual(sale.status_code, 201, sale.content)
        sale_id = sale.json()["id"]
        self.assertEqual(sale.json()["amount_due"], "60000.00")

        excessive = self.post("/api/v1/meat/sales/", {
            "customer_id": self.customer["id"],
            "lines": [{
                "batch_id": batch["id"],
                "quantity_kg": "131",
                "unit_price_per_kg": "1200",
            }],
        })
        self.assertEqual(excessive.status_code, 409)

        payment = self.post(f"/api/v1/meat/sales/{sale_id}/payments/", {
            "account_id": self.account["id"],
            "amount": "10000",
        })
        self.assertEqual(payment.status_code, 201, payment.content)
        refreshed = self.client.get("/api/v1/meat/sales/").json()["results"][0]
        self.assertEqual(refreshed["total_paid"], "10000.00")
        self.assertEqual(refreshed["amount_due"], "50000.00")


class Phase3MachineryApiTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(
            username="phase3-machine-operator", password="test-password",
        )
        self.client.force_login(user)

    def post(self, path, payload):
        return self.client.post(
            path, data=json.dumps(payload), content_type="application/json",
        )

    def test_machine_register_usage_and_fuel_stock_issue(self):
        machine_response = self.post("/api/v1/machinery/", {
            "asset_code": "TRACTOR-01",
            "name": "Main tractor",
            "machine_type": "tractor",
            "make_model": "Model X",
        })
        self.assertEqual(machine_response.status_code, 201, machine_response.content)
        machine_id = machine_response.json()["id"]

        usage = self.post("/api/v1/machinery/usage/", {
            "machine_id": machine_id,
            "hours": "3.5",
            "operator": "Operator A",
            "activity": "Field preparation",
        })
        self.assertEqual(usage.status_code, 201, usage.content)

        item_response = self.post("/api/v1/inventory/items/", {
            "sku": "DIESEL-01",
            "name_en": "Diesel",
            "category": "diesel",
            "unit": "litre",
            "reorder_level": "10",
        })
        self.assertEqual(item_response.status_code, 201, item_response.content)
        item_id = item_response.json()["id"]
        item = InventoryItem.objects.get(pk=item_id)
        StockMovement.objects.create(
            item=item,
            movement_type=StockMovement.MovementType.OPENING,
            quantity="100",
        )

        fuel = self.post("/api/v1/machinery/fuel/", {
            "machine_id": machine_id,
            "inventory_item_id": item_id,
            "quantity": "15.5",
        })
        self.assertEqual(fuel.status_code, 201, fuel.content)
        self.assertEqual(fuel.json()["quantity"], "15.500")
        stock = self.client.get("/api/v1/inventory/items/").json()["results"][0]
        self.assertEqual(stock["current_stock"], "84.500")

    def test_machine_fuel_rejects_non_diesel_item(self):
        machine = self.post("/api/v1/machinery/", {
            "asset_code": "TRACTOR-02",
            "name": "Second tractor",
            "machine_type": "tractor",
        }).json()
        item = self.post("/api/v1/inventory/items/", {
            "sku": "FEED-02",
            "name_en": "Feed",
            "category": "feed",
            "unit": "kg",
        }).json()
        response = self.post("/api/v1/machinery/fuel/", {
            "machine_id": machine["id"],
            "inventory_item_id": item["id"],
            "quantity": "5",
        })
        self.assertEqual(response.status_code, 404)


class Phase3OperationsSummaryTests(TestCase):
    def test_summary_endpoint_returns_counts_alerts_and_production(self):
        user = get_user_model().objects.create_user(
            username="phase3-summary-user", password="test-password",
        )
        self.client.force_login(user)
        response = self.client.get("/api/v1/operations/summary/")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("counts", payload)
        self.assertIn("production", payload)
        self.assertIn("low_stock_items", payload)
        self.assertIn("upcoming_harvests_30_days", payload)
