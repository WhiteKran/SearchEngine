"""Unit tests for query-term extraction."""

import unittest

from lore.terms import terms


class TermsTests(unittest.TestCase):
    def test_stops_common_words(self):
        self.assertEqual(terms("What opens the Moon Gate?"), {"opens", "moon", "gate"})

    def test_empty_after_stops(self):
        self.assertEqual(terms("the the what is"), set())

    def test_keeps_numbers(self):
        self.assertIn("2024", terms("Session notes from 2024"))


if __name__ == "__main__":
    unittest.main()
