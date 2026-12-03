"""How-it-works rules retrieval must keep linked recovery clauses."""

import tempfile
import unittest
from pathlib import Path

from lore.agent import run_agent
from lore.composer import focus_table_row_evidence
from lore.explorer import searchable_line


class ExhaustionRulesTests(unittest.TestCase):
    def test_searchable_line_keeps_link_label(self):
        text = searchable_line(
            "Finishing a [long rest](https://roll20.net/compendium/dnd5e/Rules:Resting) "
            "reduces exhaustion if the creature ingested food and drink."
        )
        self.assertIn("long rest", text)
        self.assertIn("food and drink", text)
        self.assertNotIn("http", text)

    def test_exhaustion_includes_long_rest_recovery(self):
        root = Path(__file__).resolve().parents[1] / "sample"
        note = root / "Rules" / "Conditions" / "Exhaustion.md"
        if not note.is_file():
            self.skipTest("missing Exhaustion.md")
        payload = run_agent(
            "How does exhaustion work?",
            corpus=root,
            map_path=Path(tempfile.mkdtemp()) / "map.json",
            rebuild=True,
            model=None,
        )
        self.assertTrue(payload["plan"]["rules_lookup"])
        joined = "\n".join(row["passage"] for row in payload["results"])
        self.assertIn("long rest", joined.lower())
        self.assertIn("food", joined.lower())
        self.assertTrue(
            all(
                row["file"] == "Rules/Conditions/Exhaustion.md"
                for row in payload["results"]
            )
        )

    def test_panic_attack_87th_outcome(self):
        root = Path(__file__).resolve().parents[1] / "sample"
        note = root / "Rules" / "Features" / "Panic Attack.md"
        if not note.is_file():
            self.skipTest("missing Panic Attack.md")
        payload = run_agent(
            "What is the 87th outcome of a panic attack?",
            corpus=root,
            map_path=Path(tempfile.mkdtemp()) / "map.json",
            rebuild=True,
            model=None,
        )
        joined = "\n".join(row["passage"] for row in payload["results"])
        self.assertIn("lavender", joined.lower())
        self.assertIn("bacon", joined.lower())
        top = payload["results"][0]["passage"].lower()
        self.assertTrue("lavender" in top or "87" in top)

    def test_focus_keeps_only_requested_table_row(self):
        evidence = [
            {"file": "x.md", "line": -1, "passage": "Panic Attack", "source_kind": "filename"},
            {"file": "x.md", "line": 5, "passage": "Panic Attack Table"},
            {
                "file": "x.md",
                "line": 9,
                "passage": "| 5   | You become extremely charismatic for 1 minute.",
            },
            {
                "file": "x.md",
                "line": 46,
                "passage": "| 40  | A fissure to opens beneath your feet.",
            },
        ]
        focused, wanted = focus_table_row_evidence(
            "What is the 40th outcome of a panic attack?", evidence
        )
        self.assertEqual(wanted, {40})
        passages = [row["passage"] for row in focused]
        self.assertTrue(any("fissure" in p for p in passages))
        self.assertFalse(any("charismatic" in p for p in passages))

    def test_panic_attack_hits_feature_note(self):
        root = Path(__file__).resolve().parents[1] / "sample"
        note = root / "Rules" / "Features" / "Panic Attack.md"
        if not note.is_file():
            self.skipTest("missing Panic Attack.md")
        payload = run_agent(
            "How do panic attacks work?",
            corpus=root,
            map_path=Path(tempfile.mkdtemp()) / "map.json",
            rebuild=True,
            model=None,
        )
        files = {row["file"] for row in payload["results"]}
        self.assertEqual(files, {"Rules/Features/Panic Attack.md"})
        joined = "\n".join(row["passage"] for row in payload["results"])
        self.assertIn("Panic Attack Table", joined)
        self.assertGreaterEqual(len(payload["results"]), 50)
        # Reading order: early table rows before late ones.
        lines = [row["line"] for row in payload["results"] if row["line"] > 0]
        self.assertEqual(lines, sorted(lines))


if __name__ == "__main__":
    unittest.main()
