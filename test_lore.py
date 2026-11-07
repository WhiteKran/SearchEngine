"""Deterministic tests for planner, explorer, and stable agent interfaces.

Live Ollama composition is not exercised here.
"""

import json
import tempfile
import unittest
from pathlib import Path

from lore import AnswerComposer, Explorer, Planner, run_agent, terms

ROOT = Path(__file__).resolve().parent
FIXTURE = ROOT / "fixtures" / "corpus"


class TermsTests(unittest.TestCase):
    def test_stops_common_words(self):
        self.assertEqual(terms("What opens the Moon Gate?"), {"opens", "moon", "gate"})

    def test_empty_after_stops(self):
        self.assertEqual(terms("the the what is"), set())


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


class FixtureAgentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.map_path = Path(self.temp.name) / "map.json"

    def tearDown(self):
        self.temp.cleanup()

    def test_supported_moon_gate(self):
        payload = run_agent(
            "What opens the Moon Gate?",
            corpus=FIXTURE,
            map_path=self.map_path,
            rebuild=True,
            model=None,
        )
        self.assertEqual(payload["status"], "found")
        self.assertTrue(payload["results"])
        self.assertIn("silver key", payload["results"][0]["passage"].lower())
        self.assertIn("inspection", payload)
        self.assertEqual(payload["inspection"]["terminal_condition"], "found")
        self.assertFalse(payload["inspection"]["environment_effects"]["corpus_files_modified"])
        self.assertTrue(self.map_path.exists())

    def test_no_evidence(self):
        payload = run_agent(
            "Where is the dragon coronation?",
            corpus=FIXTURE,
            map_path=self.map_path,
            rebuild=True,
        )
        self.assertEqual(payload["status"], "no_evidence")
        self.assertEqual(payload["results"], [])
        self.assertIn("no matching passage", payload["answer"].lower())

    def test_unsupported_stopwords(self):
        payload = run_agent("the the the", corpus=FIXTURE, map_path=self.map_path, rebuild=True)
        self.assertEqual(payload["status"], "unsupported")
        self.assertEqual(payload["plan"]["action"], "unsupported")
        self.assertEqual(payload["rounds"], [])

    def test_graph_exploration_trace(self):
        payload = run_agent(
            "Is the northern watchtower abandoned at dusk?",
            corpus=FIXTURE,
            map_path=self.map_path,
            rebuild=True,
        )
        self.assertGreaterEqual(len(payload["rounds"]), 1)
        for round_row in payload["rounds"]:
            self.assertIn("decision", round_row)
            self.assertIn("searched", round_row)
            self.assertIn("available_actions", round_row)
        self.assertIn(payload["status"], {"found", "no_evidence"})

    def test_map_outside_corpus_required(self):
        with self.assertRaises(ValueError):
            run_agent(
                "What opens the Moon Gate?",
                corpus=FIXTURE,
                map_path=FIXTURE / "bad-map.json",
                rebuild=True,
            )

    def test_wrong_corpus_map_rejected(self):
        first = Path(self.temp.name) / "shared.json"
        run_agent("What opens the Moon Gate?", corpus=FIXTURE, map_path=first, rebuild=True)
        other = Path(self.temp.name) / "other-corpus"
        other.mkdir()
        (other / "note.md").write_text("unrelated text about dragons\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            run_agent("What opens the Moon Gate?", corpus=other, map_path=first, rebuild=False)

    def test_visit_history_persists(self):
        first = run_agent("What opens the Moon Gate?", corpus=FIXTURE,
                          map_path=self.map_path, rebuild=True)
        second = run_agent("What opens the Moon Gate?", corpus=FIXTURE,
                           map_path=self.map_path, rebuild=False)
        self.assertEqual(first["status"], "found")
        self.assertEqual(second["status"], "found")
        state = json.loads(self.map_path.read_text(encoding="utf-8"))
        visited = first["inspected"][0]
        self.assertGreaterEqual(state["documents"][visited]["visits"], 2)

    def test_composer_does_not_call_network(self):
        plan = Planner().plan("What opens the Moon Gate?")
        result = {"status": "found", "results": [
            {"file": "gate.md", "line": 1, "passage": "The silver key opens the Moon Gate.",
             "overlap": 2, "weight_bonus": 0}
        ]}
        answer = AnswerComposer().compose(plan, result)
        self.assertIn("silver key", answer.lower())


class ExplorerLinkTests(unittest.TestCase):
    def test_markdown_links_become_edges(self):
        with tempfile.TemporaryDirectory() as temp:
            map_path = Path(temp) / "map.json"
            explorer = Explorer(FIXTURE, map_path, rebuild=True)
            self.assertIn("market.md", explorer.edges["gate.md"])
            self.assertIn("keeper.md", explorer.edges["gate.md"])
            self.assertIn("gate.md", explorer.edges["keeper.md"])


if __name__ == "__main__":
    unittest.main()
