"""Integration tests for the full run_agent path on the fixture corpus."""

import json
import tempfile
import unittest
from pathlib import Path

from lore.agent import run_agent

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "corpus"


class AgentPathTests(unittest.TestCase):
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
        self.assertIn(payload["status"], {"found", "partial_support", "no_evidence"})

    def test_partial_support_watchtower(self):
        payload = run_agent(
            "Is the northern watchtower abandoned at dusk?",
            corpus=FIXTURE,
            map_path=self.map_path,
            rebuild=True,
        )
        self.assertEqual(payload["status"], "partial_support")
        self.assertTrue(payload["results"])
        self.assertIn("abandoned", payload["results"][0]["passage"].lower())
        self.assertIn("partial", payload["answer"].lower())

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
        first = run_agent(
            "What opens the Moon Gate?",
            corpus=FIXTURE,
            map_path=self.map_path,
            rebuild=True,
        )
        second = run_agent(
            "What opens the Moon Gate?",
            corpus=FIXTURE,
            map_path=self.map_path,
            rebuild=False,
        )
        self.assertEqual(first["status"], "found")
        self.assertEqual(second["status"], "found")
        state = json.loads(self.map_path.read_text(encoding="utf-8"))
        visited = first["inspected"][0]
        self.assertGreaterEqual(state["documents"][visited]["visits"], 2)


if __name__ == "__main__":
    unittest.main()
