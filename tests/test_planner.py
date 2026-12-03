"""Unit tests for Planner plan construction and seed gating."""

import tempfile
import unittest
from pathlib import Path

from lore.explorer import Explorer
from lore.planner import Planner
from lore.terms import terms

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "corpus"


class PlannerTests(unittest.TestCase):
    def test_unsupported_empty_query(self):
        plan = Planner().plan("   ")
        self.assertEqual(plan["action"], "unsupported")
        self.assertEqual(plan["terms"], [])

    def test_identity_mode(self):
        plan = Planner().plan("Who is Schmebulock?")
        self.assertTrue(plan["identity_lookup"])
        self.assertEqual(plan["action"], "search")

    def test_is_name_of_not_catalog(self):
        plan = Planner().plan("Is Schmebulock the name of a player character?")
        self.assertFalse(plan["catalog_lookup"])
        self.assertTrue(plan["evaluate_lookup"])
        self.assertIn("schmebulock", plan["terms"])

    def test_names_of_gods_still_catalog(self):
        plan = Planner().plan("What are the names of the gods?")
        self.assertTrue(plan["catalog_lookup"])
        self.assertFalse(plan["evaluate_lookup"])

    def test_rules_mode_auto(self):
        plan = Planner().plan("What is the panic attack rule table?")
        self.assertTrue(plan["rules_lookup"])

    def test_how_does_work_is_rules(self):
        plan = Planner().plan("How does exhaustion work?")
        self.assertTrue(plan["rules_lookup"])
        self.assertIsNone(plan["result_limit"])

    def test_lore_mode_defaults(self):
        plan = Planner().plan("Where was the Phoenix Crown lost?", mode="lore")
        self.assertFalse(plan["rules_lookup"])
        self.assertFalse(plan["identity_lookup"])
        self.assertEqual(plan["round_limit"], 3)
        self.assertEqual(plan["result_limit"], 5)

    def test_how_many_capacity_is_not_catalog(self):
        plan = Planner().plan(
            "How many magic items can a creature attune to at the same time?"
        )
        self.assertFalse(plan["catalog_lookup"])
        self.assertFalse(plan["count_lookup"])
        self.assertIn("attune", plan["terms"])

    def test_how_many_category_still_catalog(self):
        plan = Planner().plan("How many planes are there?")
        self.assertTrue(plan["count_lookup"])
        self.assertTrue(plan["catalog_lookup"])

    def test_rules_subject_overrides_catalog(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "corpus"
            rules = root / "Rules"
            rules.mkdir(parents=True)
            (rules / "Attunement.md").write_text(
                "A creature can be attuned to no more than three magic items at a time.\n",
                encoding="utf-8",
            )
            (root / "Time").mkdir()
            (root / "Time" / "Timeline.md").write_text("A timeline of events.\n", encoding="utf-8")
            map_path = Path(tmp) / "map.json"
            explorer = Explorer(root, map_path, rebuild=True)
            # Force the old failure mode: catalog plan, but Rules/Attunement is the subject.
            # Use plan() so capacity gating + normalization apply, then force the
            # old catalog short-circuit path to prove the Rules override.
            plan = Planner().plan(
                "How many magic items can a creature attune to at the same time?"
            )
            plan = {
                **plan,
                "catalog_lookup": True,
                "count_lookup": True,
                "rules_lookup": False,
            }
            result = Planner().run(plan, explorer, weighted=False)
            self.assertNotEqual(result["rounds"][0]["decision"], "return_catalog")
            files = {row["file"] for row in result["results"]}
            self.assertTrue(any(path.endswith("Rules/Attunement.md") for path in files))
            blob = " ".join(row["passage"].lower() for row in result["results"])
            self.assertTrue("three" in blob or "attun" in blob)

    def test_absent_query_concepts_short_circuits(self):
        with tempfile.TemporaryDirectory() as tmp:
            map_path = Path(tmp) / "map.json"
            explorer = Explorer(FIXTURE, map_path, rebuild=True)
            plan = Planner().plan("Where is the dragon coronation?")
            result = Planner().run(plan, explorer, weighted=True)
            self.assertEqual(result["status"], "no_evidence")
            self.assertEqual(result["inspected"], [])
            self.assertEqual(result["rounds"][0]["decision"], "return_absent_query_concepts")
            self.assertIn("coronation", result["rounds"][0]["absent_concepts"])

    def test_on_round_callback_emits_events(self):
        events = []
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "corpus"
            root.mkdir()
            (root / "Gate.md").write_text("The moon gate opens with a silver key.\n", encoding="utf-8")
            (root / "Key.md").write_text("A silver key for the moon gate.\n", encoding="utf-8")
            explorer = Explorer(root, Path(tmp) / "map.json", rebuild=True)
            plan = Planner().plan("What opens the moon gate?")
            Planner().run(plan, explorer, weighted=False, on_round=events.append)
        self.assertTrue(events)
        self.assertTrue(any(ev.get("event") == "round" for ev in events))
        self.assertEqual(events[-1].get("event"), "terminal")

    def test_no_viable_seeds_when_all_concepts_present_but_weak(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "corpus"
            root.mkdir()
            (root / "Dragons.md").write_text("Dragons live in mountains.\n", encoding="utf-8")
            (root / "Unrelated.md").write_text("A coronation feast is held yearly.\n", encoding="utf-8")
            map_path = Path(tmp) / "map.json"
            explorer = Explorer(root, map_path, rebuild=True)
            # Both concepts exist somewhere, but no note covers both strongly.
            plan = Planner().plan("Where is the dragon coronation?")
            result = Planner().run(plan, explorer, weighted=True)
            self.assertIn(result["status"], {"no_evidence", "partial_support"})
            if result["status"] == "no_evidence" and result["rounds"]:
                self.assertIn(
                    result["rounds"][0]["decision"],
                    {"return_no_viable_seeds", "return_search_exhausted", "return_round_limit"},
                )


if __name__ == "__main__":
    unittest.main()

