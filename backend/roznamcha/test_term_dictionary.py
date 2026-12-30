from django.test import SimpleTestCase

from roznamcha.term_dictionary import dictionary_size, lookup_term


class TermDictionaryTests(SimpleTestCase):
    def test_dictionary_contains_500_terms(self):
        self.assertEqual(dictionary_size(), 500)

    def test_lookup_matches_known_term(self):
        matched = lookup_term("ڈیزل خرچ")
        self.assertIsNotNone(matched)
        self.assertEqual(matched["entry_type"], "expense")
        self.assertTrue(matched["term_en"])
