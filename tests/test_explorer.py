"""Unit tests for Explorer indexing and link graph."""

import tempfile
import unittest
from pathlib import Path

from lore.explorer import Explorer, parse_aliases

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "corpus"


class ExplorerLinkTests(unittest.TestCase):
    def test_markdown_links_become_edges(self):
        with tempfile.TemporaryDirectory() as temp:
            map_path = Path(temp) / "map.json"
            explorer = Explorer(FIXTURE, map_path, rebuild=True)
            self.assertIn("market.md", explorer.edges["gate.md"])
            self.assertIn("keeper.md", explorer.edges["gate.md"])
            self.assertIn("gate.md", explorer.edges["keeper.md"])

    def test_rank_finds_silver_key_passage(self):
        with tempfile.TemporaryDirectory() as temp:
            map_path = Path(temp) / "map.json"
            explorer = Explorer(FIXTURE, map_path, rebuild=True)
            row = explorer.rank("gate.md", {"opens", "moon", "gate"}, weighted=False)
            self.assertGreaterEqual(row["overlap"], 2)
            self.assertIn("silver key", row["passage"].lower())

    def test_record_visits_increments(self):
        with tempfile.TemporaryDirectory() as temp:
            map_path = Path(temp) / "map.json"
            explorer = Explorer(FIXTURE, map_path, rebuild=True)
            before = explorer.docs["gate.md"]["visits"]
            explorer.record_visits({"gate.md"})
            self.assertEqual(explorer.docs["gate.md"]["visits"], before + 1)

    def test_parse_aliases_from_front_matter(self):
        raw = "---\naliases:\n  - Angel\n---\nBody text\n"
        self.assertEqual(parse_aliases(raw), ["Angel"])

    def test_subject_match_uses_aliases(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "corpus"
            root.mkdir()
            (root / "Onyx Angel Astor.md").write_text(
                "---\naliases:\n  - Angel\n---\nTriggers: black beard\n",
                encoding="utf-8",
            )
            map_path = Path(temp) / "map.json"
            explorer = Explorer(root, map_path, rebuild=True)
            name = "Onyx Angel Astor.md"
            self.assertEqual(explorer.docs[name]["aliases"], ["Angel"])
            self.assertTrue(explorer.alias_match(name, {"angel", "panic", "trigger"}))
            self.assertTrue(explorer.subject_match(name, {"angel", "panic", "trigger"}))
            self.assertEqual(explorer.subject_rank(name, {"angel", "panic", "trigger"}), 2)

    def test_subject_note_keeps_body_without_title_overlap(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "corpus"
            root.mkdir()
            (root / "Etruves.md").write_text("True Elves\n", encoding="utf-8")
            map_path = Path(temp) / "map.json"
            explorer = Explorer(root, map_path, rebuild=True)
            tokens = {"etruve", "etruves"}
            rows = explorer.search(["Etruves.md"], tokens, False, False, False)
            passages = [row["passage"] for row in rows]
            self.assertIn("True Elves", passages)
            self.assertIn("Etruves", passages)




if __name__ == "__main__":
    unittest.main()

