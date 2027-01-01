"""Unit tests for Roznamcha bucket classification, reconciliation, and OCR parsing.

Uses plain unittest so these tests run both inside Django's test runner and
standalone without a database.
"""
import unittest

from roznamcha.classifier import classify_entry, normalize_urdu_text, reconcile_page_summary


class ClassifierTests(unittest.TestCase):
    def test_real_register_staff_entries(self):
        for text in ("میاں خان چوکیدار", "ریاض بیلدار", "ریاض ڈرائیور", "نور محمد بیلدار"):
            result = classify_entry(description_ur=text, entry_type_hint="expense")
            self.assertEqual(result["register_bucket"], "staff", text)
            self.assertEqual(result["category"], "labor", text)

    def test_real_register_fuel_and_maintenance(self):
        petrol = classify_entry(description_ur="پیٹرول موٹر سائیکل")
        self.assertEqual(petrol["entry_type"], "expense")
        self.assertEqual(petrol["register_bucket"], "roznamcha")
        self.assertEqual(petrol["category"], "fuel")
        self.assertEqual(petrol["department"], "machinery")

        belt = classify_entry(description_ur="سیٹ بیلٹ")
        self.assertEqual(belt["entry_type"], "expense")
        self.assertEqual(belt["category"], "maintenance")
        self.assertEqual(belt["department"], "machinery")

    def test_real_register_transport_income_and_expense(self):
        income = classify_entry(
            description_ur="سعد خاں تین ڈھول گاڑی کرایہ",
            entry_type_hint="income",
        )
        self.assertEqual(income["entry_type"], "income")
        self.assertEqual(income["register_bucket"], "roznamcha")
        self.assertEqual(income["category"], "transport_income")

        expense = classify_entry(
            description_ur="55 جانور گاڑی کرایہ",
            entry_type_hint="expense",
        )
        self.assertEqual(expense["entry_type"], "expense")
        self.assertEqual(expense["category"], "transport")

    def test_real_register_milk_income(self):
        result = classify_entry(description_ur="دودھ خورشید والا")
        self.assertEqual(result["entry_type"], "income")
        self.assertEqual(result["category"], "milk_sale")
        self.assertEqual(result["department"], "livestock")

    def test_stock_bucket_for_bulk_inputs_and_not_sales(self):
        urea = classify_entry(description_ur="10 بیگ یوریا کھاد خرید", entry_type_hint="expense")
        self.assertEqual(urea["register_bucket"], "stock")
        self.assertEqual(urea["department"], "agriculture")

        diesel_stock = classify_entry(description_ur="200 لیٹر ڈیزل خرید", entry_type_hint="expense")
        self.assertEqual(diesel_stock["register_bucket"], "stock")
        self.assertEqual(diesel_stock["category"], "fuel")

        silage_sale = classify_entry(description_ur="سلج فروخت", entry_type_hint="income")
        self.assertEqual(silage_sale["register_bucket"], "roznamcha")
        self.assertEqual(silage_sale["category"], "silage_sale")
        self.assertEqual(silage_sale["department"], "silage")

    def test_utilities_and_veterinary(self):
        util = classify_entry(description_ur="ٹیوب ویل بجلی بل")
        self.assertEqual(util["category"], "utilities")

        vet = classify_entry(description_ur="ویکسین جانور")
        self.assertEqual(vet["category"], "veterinary")
        self.assertEqual(vet["department"], "livestock")

    def test_arabic_urdu_normalization(self):
        self.assertEqual(
            normalize_urdu_text("پيٹرول كرايہ ۲٬۵۰۰"),
            normalize_urdu_text("پیٹرول کرایہ 2,500"),
        )


class ReconciliationTests(unittest.TestCase):
    def test_exact_reconciliation_matches_dec26_register_page(self):
        rows = [
            {"entry_type": "income", "amount": "35000.00"},
            {"entry_type": "expense", "amount": "2500.00"},
            {"entry_type": "expense", "amount": "1000.00"},
            {"entry_type": "expense", "amount": "6000.00"},
            {"entry_type": "expense", "amount": "1000.00"},
            {"entry_type": "expense", "amount": "10000.00"},
            {"entry_type": "expense", "amount": "10000.00"},
            {"entry_type": "expense", "amount": "500.00"},
            {"entry_type": "expense", "amount": "200.00"},
        ]
        summary = {
            "opening_bbf": "10750",
            "total_income": "35000",
            "total_expense": "31200",
            "closing_balance": "14550",
        }
        result = reconcile_page_summary(rows, summary)
        self.assertTrue(result["reconciled"])
        self.assertEqual(result["income_sum"], "35000.00")
        self.assertEqual(result["expense_sum"], "31200.00")
        self.assertEqual(result["expected_closing"], "14550.00")
        self.assertEqual(result["warnings"], [])
        self.assertEqual(result["discrepancies"], [])

    def test_rounding_difference_matches_dec24_register_page(self):
        # 57696 + 88000 - 127800 = 17896 vs handwritten 17900 (diff = -4)
        rows = [
            {"entry_type": "income", "amount": "88000"},
            {"entry_type": "expense", "amount": "30000"},
            {"entry_type": "expense", "amount": "88000"},
            {"entry_type": "expense", "amount": "9800"},
        ]
        summary = {
            "opening_bbf": "57696",
            "total_income": "88000",
            "total_expense": "127800",
            "closing_balance": "17900",
        }
        result = reconcile_page_summary(rows, summary)
        self.assertTrue(result["reconciled"])
        self.assertEqual(len(result["warnings"]), 1)
        self.assertEqual(result["warnings"][0]["difference"], "-4.00")
        self.assertEqual(result["discrepancies"], [])

    def test_large_mismatch_flags_unreconciled(self):
        rows = [{"entry_type": "expense", "amount": "1000.00"}]
        summary = {
            "opening_bbf": "5000",
            "total_income": "0",
            "total_expense": "1500",
            "closing_balance": "3500",
        }
        result = reconcile_page_summary(rows, summary)
        self.assertFalse(result["reconciled"])
        self.assertEqual(len(result["discrepancies"]), 1)
        self.assertEqual(result["discrepancies"][0]["check"], "expense_sum_vs_total")
