import json
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase

from core.google_sheets import GoogleSheetsClient
from core.models import CashbookEntry, Purchase, StockMovement


class RegisterApiTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(
            username="manager",
            password="test-password",
        )
        self.client.force_login(self.user)
        manager_group, _ = Group.objects.get_or_create(name="Manager")
        self.user.groups.add(manager_group)

    def post_json(self, path, data):
        return self.client.post(
            path,
            data=json.dumps(data),
            content_type="application/json",
        )

    def test_register_endpoints_require_authentication(self):
        self.client.logout()

        response = self.client.get("/api/v1/suppliers/")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Authentication required.")

    def test_supplier_can_be_created_updated_and_archived(self):
        response = self.post_json(
            "/api/v1/suppliers/",
            {"name_en": "Green Fields", "name_ur": "گرین فیلڈز", "phone": "0300"},
        )

        self.assertEqual(response.status_code, 201)
        supplier_id = response.json()["id"]
        self.assertEqual(response.json()["name_ur"], "گرین فیلڈز")

        response = self.client.patch(
            f"/api/v1/suppliers/{supplier_id}/",
            data=json.dumps({"phone": "0311"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["phone"], "0311")

        response = self.client.delete(f"/api/v1/suppliers/{supplier_id}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/suppliers/").json()["results"], [])
        self.assertEqual(
            len(
                self.client.get(
                    "/api/v1/suppliers/?include_inactive=true"
                ).json()["results"]
            ),
            1,
        )

    def test_inventory_stock_is_derived_from_append_only_movements(self):
        response = self.post_json(
            "/api/v1/inventory/items/",
            {
                "sku": "FEED-01",
                "name_en": "Cattle feed",
                "name_ur": "مویشیوں کا چارہ",
                "category": "feed",
                "unit": "kg",
            },
        )
        self.assertEqual(response.status_code, 201)
        item_id = response.json()["id"]

        response = self.post_json(
            "/api/v1/inventory/stock-movements/",
            {
                "item_id": item_id,
                "movement_type": "opening",
                "quantity": "100",
            },
        )
        self.assertEqual(response.status_code, 201)

        response = self.post_json(
            "/api/v1/inventory/stock-movements/",
            {
                "item_id": item_id,
                "movement_type": "issue",
                "quantity": "30",
            },
        )
        self.assertEqual(response.status_code, 201)

        response = self.client.get("/api/v1/inventory/items/").json()
        self.assertEqual(response["results"][0]["current_stock"], "70.000")

        response = self.post_json(
            "/api/v1/inventory/stock-movements/",
            {
                "item_id": item_id,
                "movement_type": "issue",
                "quantity": "71",
            },
        )
        self.assertEqual(response.status_code, 409)
        self.assertIn("Insufficient stock", response.json()["errors"]["quantity"][0])

    def test_invalid_contact_and_duplicate_inventory_sku_are_rejected(self):
        response = self.post_json(
            "/api/v1/customers/",
            {"name_en": "Customer", "email": "not-an-email"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.json()["errors"])

        item = {
            "sku": "DIESEL-01",
            "name_en": "Diesel",
            "category": "diesel",
            "unit": "L",
        }
        self.assertEqual(
            self.post_json("/api/v1/inventory/items/", item).status_code,
            201,
        )
        response = self.post_json("/api/v1/inventory/items/", item)
        self.assertEqual(response.status_code, 409)

    def test_purchase_receipt_and_split_payments_reconcile_stock_and_cash_accounts(self):
        supplier = self.post_json(
            "/api/v1/suppliers/",
            {"name_en": "Farm Supply"},
        ).json()
        item = self.post_json(
            "/api/v1/inventory/items/",
            {
                "sku": "SEED-01",
                "name_en": "Wheat seed",
                "category": "seed",
                "unit": "kg",
            },
        ).json()
        cash_account = self.post_json(
            "/api/v1/cashbook/accounts/",
            {
                "name": "Petty cash",
                "account_type": "cash",
                "opening_balance": "1000",
            },
        ).json()
        second_cash_account = self.post_json(
            "/api/v1/cashbook/accounts/",
            {
                "name": "Field cash",
                "account_type": "cash",
                "opening_balance": "500",
            },
        ).json()

        response = self.post_json(
            "/api/v1/purchases/",
            {
                "supplier_id": supplier["id"],
                "purchase_date": "2026-12-28",
                "invoice_number": "INV-17",
                "lines": [
                    {
                        "item_id": item["id"],
                        "quantity": "10",
                        "unit_cost": "5.25",
                    }
                ],
            },
        )
        self.assertEqual(response.status_code, 201)
        purchase = response.json()
        self.assertEqual(purchase["total"], "52.50")
        self.assertEqual(purchase["payment_status"], "unpaid")
        self.assertEqual(
            StockMovement.objects.filter(
                purchase_line__purchase_id=purchase["id"],
            ).count(),
            1,
        )
        self.assertEqual(
            self.client.get("/api/v1/inventory/items/").json()["results"][0][
                "current_stock"
            ],
            "10.000",
        )

        response = self.post_json(
            f"/api/v1/purchases/{purchase['id']}/payments/",
            {
                "account_id": cash_account["id"],
                "amount": "20.00",
                "payment_method": "cash",
            },
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            self.client.get(f"/api/v1/purchases/{purchase['id']}/").json()[
                "payment_status"
            ],
            "part_paid",
        )

        response = self.post_json(
            f"/api/v1/purchases/{purchase['id']}/payments/",
            {
                "account_id": second_cash_account["id"],
                "amount": "32.50",
                "payment_method": "cash",
            },
        )
        self.assertEqual(response.status_code, 201)
        purchase_after_payment = self.client.get(
            f"/api/v1/purchases/{purchase['id']}/"
        ).json()
        self.assertEqual(purchase_after_payment["payment_status"], "paid")
        self.assertEqual(purchase_after_payment["amount_due"], "0.00")

        accounts = {
            account["id"]: account
            for account in self.client.get(
                "/api/v1/cashbook/accounts/"
            ).json()["results"]
        }
        self.assertEqual(accounts[cash_account["id"]]["balance"], "980.00")
        self.assertEqual(
            accounts[second_cash_account["id"]]["balance"],
            "467.50",
        )
        self.assertEqual(
            CashbookEntry.objects.filter(purchase_id=purchase["id"]).count(),
            2,
        )

    def test_expense_payment_is_a_linked_cashbook_outflow(self):
        account = self.post_json(
            "/api/v1/cashbook/accounts/",
            {"name": "Cash", "account_type": "cash", "opening_balance": "200"},
        ).json()
        response = self.post_json(
            "/api/v1/expenses/",
            {
                "category": "maintenance",
                "department": "machinery",
                "amount": "75.00",
                "description": "Tractor service",
            },
        )
        self.assertEqual(response.status_code, 201)
        expense_id = response.json()["id"]
        self.assertEqual(response.json()["payment_status"], "unpaid")

        response = self.post_json(
            f"/api/v1/expenses/{expense_id}/payments/",
            {"account_id": account["id"], "amount": "25.00"},
        )
        self.assertEqual(response.status_code, 201)
        expense = self.client.get(f"/api/v1/expenses/{expense_id}/").json()
        self.assertEqual(expense["payment_status"], "part_paid")
        self.assertEqual(expense["amount_due"], "50.00")

        response = self.post_json(
            f"/api/v1/expenses/{expense_id}/payments/",
            {"account_id": account["id"], "amount": "50.01"},
        )
        self.assertEqual(response.status_code, 409)

        entries = self.client.get(
            "/api/v1/cashbook/entries/",
        ).json()["results"]
        payment = next(entry for entry in entries if entry["expense_id"] == expense_id)
        self.assertEqual(payment["entry_type"], "outflow")
        self.assertEqual(payment["amount"], "25.00")
        self.assertEqual(payment["currency"], "PKR")
        self.assertEqual(
            self.client.get(
                "/api/v1/cashbook/accounts/"
            ).json()["results"][0]["balance"],
            "175.00",
        )

    def test_cashbook_rejects_unlinked_outflows_and_duplicate_openings(self):
        response = self.post_json(
            "/api/v1/cashbook/accounts/",
            {"name": "Deferred bank", "account_type": "bank"},
        )
        self.assertEqual(response.status_code, 400)

        account = self.post_json(
            "/api/v1/cashbook/accounts/",
            {"name": "Cash", "account_type": "cash", "opening_balance": "100"},
        ).json()

        response = self.post_json(
            "/api/v1/cashbook/entries/",
            {
                "account_id": account["id"],
                "entry_type": "outflow",
                "amount": "10",
            },
        )
        self.assertEqual(response.status_code, 400)

        response = self.post_json(
            "/api/v1/cashbook/entries/",
            {
                "account_id": account["id"],
                "entry_type": "opening",
                "amount": "10",
            },
        )
        self.assertEqual(response.status_code, 409)

    def test_purchase_requires_lines_and_manual_stock_receipts_are_rejected(self):
        supplier = self.post_json(
            "/api/v1/suppliers/",
            {"name_en": "Farm Supply"},
        ).json()
        response = self.post_json(
            "/api/v1/purchases/",
            {"supplier_id": supplier["id"], "lines": []},
        )
        self.assertEqual(response.status_code, 400)

        item = self.post_json(
            "/api/v1/inventory/items/",
            {
                "sku": "FERT-01",
                "name_en": "Fertilizer",
                "category": "fertilizer",
                "unit": "bag",
            },
        ).json()
        response = self.post_json(
            "/api/v1/inventory/stock-movements/",
            {
                "item_id": item["id"],
                "movement_type": "receipt",
                "quantity": "5",
            },
        )
        self.assertEqual(response.status_code, 400)

        response = self.post_json(
            "/api/v1/purchases/",
            {
                "supplier_id": supplier["id"],
                "lines": [
                    {"item_id": item["id"], "quantity": "5", "unit_cost": "10"},
                    {"item_id": 999999, "quantity": "3", "unit_cost": "12"},
                ],
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Purchase.objects.count(), 0)
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_cashbook_accepts_manual_inflows_and_updates_balance(self):
        account = self.post_json(
            "/api/v1/cashbook/accounts/",
            {"name": "Cash", "account_type": "cash", "opening_balance": "100"},
        ).json()
        response = self.post_json(
            "/api/v1/cashbook/entries/",
            {
                "account_id": account["id"],
                "entry_type": "inflow",
                "amount": "25",
                "category": "other_income",
                "description": "Miscellaneous receipt",
                "payment_method": "cash",
            },
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            self.client.get(
                f"/api/v1/cashbook/accounts/{account['id']}/"
            ).json()["balance"],
            "125.00",
        )

    def test_operation_collections_require_authentication(self):
        self.client.logout()

        for path in (
            "/api/v1/agriculture/fields/",
            "/api/v1/agriculture/crops/",
            "/api/v1/silage/batches/",
            "/api/v1/livestock/animals/",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 401)

    def test_operation_collections_are_available_to_authenticated_users(self):
        for path in (
            "/api/v1/agriculture/fields/",
            "/api/v1/agriculture/crops/",
            "/api/v1/agriculture/seasons/",
            "/api/v1/agriculture/activities/",
            "/api/v1/agriculture/harvests/",
            "/api/v1/silage/batches/",
            "/api/v1/silage/sales/",
            "/api/v1/livestock/animals/",
            "/api/v1/livestock/feed-events/",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)


    def test_cashbook_register_search_filters_and_paginates(self):
        account = self.post_json(
            "/api/v1/cashbook/accounts/",
            {"name": "Register cash", "opening_balance": "100"},
        ).json()
        for description, amount, category in (
            ("Maize sale", "250", "sale"),
            ("Diesel purchase", "75", "fuel"),
            ("Milk sale", "125", "sale"),
        ):
            response = self.post_json(
                "/api/v1/cashbook/entries/",
                {
                    "account_id": account["id"],
                    "entry_type": "inflow",
                    "amount": amount,
                    "category": category,
                    "description": description,
                    "reference": "REG-01",
                },
            )
            self.assertEqual(response.status_code, 201)

        response = self.client.get(
            "/api/v1/cashbook/entries/?search=sale&entry_type=inflow&page=1&page_size=1"
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["pagination"]["total"], 2)
        self.assertEqual(payload["pagination"]["pages"], 2)
        self.assertEqual(len(payload["results"]), 1)
        self.assertIn("sale", payload["results"][0]["description"].lower())

        response = self.client.get(
            "/api/v1/cashbook/entries/?category=fuel"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["results"]), 1)

        response = self.client.get(
            "/api/v1/cashbook/entries/?page=0"
        )
        self.assertEqual(response.status_code, 400)

        response = self.client.get(
            "/api/v1/cashbook/entries/?entry_type=invalid"
        )
        self.assertEqual(response.status_code, 400)


class GoogleSheetsApiTests(TestCase):
    ARCHIVE_HEADERS = [
        "Doc ID",
        "Report Title",
        "Report Date",
        "Source/Department",
        "File Reference",
        "Period Covered",
        "Verification Status",
        "Notes",
    ]

    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(
            username="sheet-user",
            password="test-password",
        )
        self.client.force_login(self.user)

    def post_json(self, path, data):
        return self.client.post(
            path,
            data=json.dumps(data),
            content_type="application/json",
        )

    @patch("core.sheet_api.get_sheets_client")
    def test_archive_rows_are_read_from_google_sheet(self, get_client):
        client = Mock()
        client.get_values.return_value = [
            self.ARCHIVE_HEADERS,
            ["DOC-010", "Deposit receipt", "2026-12-28", "Finance"],
        ]
        get_client.return_value = client

        response = self.client.get(
            "/api/v1/sheet-tables/document-archive/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["results"][0]["doc_id"],
            "DOC-010",
        )
        self.assertEqual(
            response.json()["results"][0]["verification_status"],
            "",
        )
        client.get_values.assert_called_once_with(
            "'Document_Archive'!A:H"
        )

    @patch("core.sheet_api.get_sheets_client")
    def test_archive_post_appends_raw_fields_and_rejects_duplicate_ids(
        self,
        get_client,
    ):
        client = Mock()
        client.get_values.return_value = [self.ARCHIVE_HEADERS]
        get_client.return_value = client

        response = self.post_json(
            "/api/v1/sheet-tables/document-archive/",
            {
                "doc_id": "DOC-010",
                "report_title": "Deposit receipt",
                "verification_status": "Pending",
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["report_date"], "")
        client.append_values.assert_called_once_with(
            "'Document_Archive'!A:H",
            [
                "DOC-010",
                "Deposit receipt",
                "",
                "",
                "",
                "",
                "Pending",
                "",
            ],
        )

        client.get_values.return_value.append(
            ["DOC-010", "Deposit receipt"]
        )
        response = self.post_json(
            "/api/v1/sheet-tables/document-archive/",
            {"doc_id": "DOC-010", "report_title": "Duplicate"},
        )
        self.assertEqual(response.status_code, 409)
        client.append_values.assert_called_once()

    @patch("core.sheet_api.get_sheets_client")
    def test_reference_tab_update_preserves_row_id(self, get_client):
        headers = [
            "Category ID",
            "Document Date",
            "FileName",
            "DriveFileLink",
            "Original Language",
            "OCRText",
            "TranscriptionStatus",
            "VerifiedBy",
            "Notes",
        ]
        client = Mock()
        client.get_values.return_value = [
            headers,
            ["CAT-001", "", "Sales Revenue", "", "", "", "", "", "old"],
        ]
        get_client.return_value = client

        response = self.client.patch(
            "/api/v1/sheet-tables/category-master/CAT-001/",
            data=json.dumps({"notes": "reviewed"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["notes"], "reviewed")
        client.update_values.assert_called_once_with(
            "'Category_Master'!A2:I2",
            ["CAT-001", "", "Sales Revenue", "", "", "", "", "", "reviewed"],
        )

    @patch("core.sheet_api.get_sheets_client")
    def test_append_only_tabs_cannot_be_modified(self, get_client):
        response = self.client.patch(
            "/api/v1/sheet-tables/import-log/IMP-001/",
            data=json.dumps({"remarks": "changed"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 405)
        self.assertEqual(response["Allow"], "GET")
        get_client.assert_not_called()

    @patch("core.sheet_api.get_sheets_client")
    def test_sheet_header_mismatch_is_reported(self, get_client):
        client = Mock()
        client.get_values.return_value = [["Wrong Header"]]
        get_client.return_value = client

        response = self.client.get(
            "/api/v1/sheet-tables/document-archive/"
        )

        self.assertEqual(response.status_code, 503)
        self.assertIn("unexpected headers", response.json()["detail"])

    def test_unlisted_formula_tabs_are_not_exposed(self):
        response = self.client.get(
            "/api/v1/sheet-tables/daily-summary/"
        )

        self.assertEqual(response.status_code, 404)

    def test_sheet_api_requires_authentication(self):
        self.client.logout()

        response = self.client.get(
            "/api/v1/sheet-tables/document-archive/"
        )

        self.assertEqual(response.status_code, 401)


class GoogleSheetsClientTests(TestCase):
    def test_writes_use_raw_values_and_encoded_ranges(self):
        response = Mock()
        response.json.return_value = {"updates": {}}
        session = Mock()
        session.request.return_value = response
        client = GoogleSheetsClient("sheet/id", session)

        client.append_values("'Document_Archive'!A:H", ["DOC-010", "Title"])

        session.request.assert_called_once_with(
            "POST",
            "https://sheets.googleapis.com/v4/spreadsheets/sheet%2Fid"
            "/values/%27Document_Archive%27%21A%3AH",
            params={
                "valueInputOption": "RAW",
                "insertDataOption": "INSERT_ROWS",
                "includeValuesInResponse": "true",
            },
            json={"values": [["DOC-010", "Title"]]},
            timeout=15,
        )


class RoznamchaApiTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(
            username="roznamcha-manager",
            password="test-password",
        )
        self.client.force_login(self.user)
        manager_group, _ = Group.objects.get_or_create(name="Manager")
        self.user.groups.add(manager_group)

    def post_json(self, path, data):
        return self.client.post(
            path,
            data=json.dumps(data),
            content_type="application/json",
        )

    def test_urdu_cashbook_description_is_saved_and_returned(self):
        account = self.post_json(
            "/api/v1/cashbook/accounts/",
            {"name": "Main Cash", "opening_balance": "1000"},
        )
        self.assertEqual(account.status_code, 201)

        response = self.post_json(
            "/api/v1/cashbook/entries/",
            {
                "account_id": account.json()["id"],
                "entry_type": "inflow",
                "amount": "250",
                "category": "milk_sale",
                "description": "Milk sale",
                "description_ur": "دودھ کی فروخت",
            },
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["description_ur"], "دودھ کی فروخت")

    def test_daily_summary_reports_opening_income_expenses_and_closing(self):
        account = self.post_json(
            "/api/v1/cashbook/accounts/",
            {"name": "Roznamcha Cash", "opening_balance": "1000"},
        )
        self.assertEqual(account.status_code, 201)
        account_id = account.json()["id"]

        income = self.post_json(
            "/api/v1/cashbook/entries/",
            {
                "account_id": account_id,
                "entry_type": "inflow",
                "amount": "250",
                "category": "sale",
            },
        )
        self.assertEqual(income.status_code, 201)

        response = self.client.get("/api/v1/cashbook/daily-summary/")
        self.assertEqual(response.status_code, 200)
        totals = response.json()["totals"]
        self.assertEqual(totals["opening_balance"], "1000.00")
        self.assertEqual(totals["total_income"], "250.00")
        self.assertEqual(totals["total_expenses"], "0")
        self.assertEqual(totals["closing_balance"], "1250.00")
