"""Unit tests for query-term extraction."""

import unittest

from lore.terms import concept_overlap, concepts, terms


class TermsTests(unittest.TestCase):
    def test_stops_common_words(self):
        tokens = terms("What opens the Moon Gate?")
        self.assertTrue({"opens", "open"} & tokens)
        self.assertTrue({"moon", "moons"} & tokens)
        self.assertTrue({"gate", "gates"} & tokens)
        self.assertNotIn("the", tokens)


    def test_empty_after_stops(self):
        self.assertEqual(terms("the the what is"), set())

    def test_keeps_numbers(self):
        self.assertIn("2024", terms("Session notes from 2024"))

    def test_strips_possessive_and_aligns_plurals(self):
        tokens = terms("What are Angel's panic attack triggers?")
        self.assertIn("angel", tokens)
        self.assertNotIn("s", tokens)
        self.assertTrue({"trigger", "triggers"} & tokens)
        self.assertTrue({"attack", "attacks"} & tokens)

    def test_die_aligns_with_death_for_orphan_titles(self):
        query = terms("What happens when a mortal dies")
        title = terms("The Death of a Mortal")
        self.assertTrue(title <= query)
        self.assertIn("death", query)
        self.assertIn("mortal", query)

    def test_concepts_collapse_plurals(self):
        tokens = terms("Where is the dragon coronation?")
        self.assertEqual(concepts(tokens), {"dragon", "coronation"})
        self.assertEqual(concept_overlap(tokens, terms("Dragons")), 1)
        self.assertEqual(concept_overlap(tokens, terms("dragon coronation")), 2)

    def test_attune_aligns_with_attunement(self):
        query = terms("How many magic items can a creature attune to?")
        title = terms("Attunement")
        self.assertTrue(title <= query)


if __name__ == "__main__":
    unittest.main()

