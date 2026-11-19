"""Unit tests for Planner plan construction."""

import unittest

from lore.planner import Planner


class PlannerTests(unittest.TestCase):
    def test_unsupported_empty_query(self):
        plan = Planner().plan("   ")
        self.assertEqual(plan["action"], "unsupported")
        self.assertEqual(plan["terms"], [])

    def test_identity_mode(self):
        plan = Planner().plan("Who is Schmebulock?")
        self.assertTrue(plan["identity_lookup"])
        self.assertEqual(plan["action"], "search")

    def test_rules_mode_auto(self):
        plan = Planner().plan("What is the panic attack rule table?")
        self.assertTrue(plan["rules_lookup"])

    def test_lore_mode_defaults(self):
        plan = Planner().plan("Where was the Phoenix Crown lost?", mode="lore")
        self.assertFalse(plan["rules_lookup"])
        self.assertFalse(plan["identity_lookup"])
        self.assertEqual(plan["round_limit"], 3)
        self.assertEqual(plan["result_limit"], 2)


if __name__ == "__main__":
    unittest.main()
