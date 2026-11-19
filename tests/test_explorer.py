"""Unit tests for Explorer indexing and link graph."""

import tempfile
import unittest
from pathlib import Path

from lore.explorer import Explorer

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


if __name__ == "__main__":
    unittest.main()
