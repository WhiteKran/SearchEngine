"""Tests for live correction note writing and graph rebuild."""

import tempfile
import unittest
from pathlib import Path

from lore.corrections import list_vault, rebuild_graph, resolve_note_path, write_note


class CorrectionTests(unittest.TestCase):
    def test_resolve_rejects_escape(self):
        with tempfile.TemporaryDirectory() as temp:
            corpus = Path(temp) / "corpus"
            corpus.mkdir()
            with self.assertRaises(ValueError):
                resolve_note_path(corpus, "../outside.md")

    def test_list_vault_from_root(self):
        with tempfile.TemporaryDirectory() as temp:
            corpus = Path(temp) / "corpus"
            (corpus / "Magic" / "Spells").mkdir(parents=True)
            (corpus / "Rules").mkdir()
            (corpus / "Root.md").write_text("hi\n", encoding="utf-8")
            (corpus / "Magic" / "Spells" / "Fireball.md").write_text("x\n", encoding="utf-8")
            root = list_vault(corpus, "")
            self.assertIn("Magic/", root["folders"])
            self.assertIn("Rules/", root["folders"])
            self.assertIn("Root.md", root["notes"])
            magic = list_vault(corpus, "Magic")
            self.assertEqual(magic["path"], "Magic")
            self.assertIn("Spells/", magic["folders"])
            with self.assertRaises(ValueError):
                list_vault(corpus, "../outside")

    def test_write_replace_and_rebuild(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            corpus = root / "corpus"
            corpus.mkdir()
            (corpus / "Eiser.md").write_text("The [[Eiser]] race.\n", encoding="utf-8")
            map_path = root / "map.json"
            path = write_note(
                corpus,
                "Cities/Belvenia.md",
                "An ancient fortress city built by the Eiser.",
                title="Belvenia",
                aliases=["Eiser City"],
                wikilinks=["Eiser"],
                mode="replace",
            )
            self.assertTrue(path.is_file())
            text = path.read_text(encoding="utf-8")
            self.assertIn("aliases:", text)
            self.assertIn("Eiser City", text)
            self.assertIn("[[Eiser]]", text)
            summary = rebuild_graph(corpus, map_path)
            self.assertEqual(summary["documents"], 2)
            self.assertTrue(map_path.is_file())

    def test_append_correction(self):
        with tempfile.TemporaryDirectory() as temp:
            corpus = Path(temp) / "corpus"
            corpus.mkdir()
            note = corpus / "Hollows.md"
            note.write_text("# Hollows\nOld text.\n", encoding="utf-8")
            write_note(
                corpus,
                "Hollows.md",
                "Hollows lost desires and memories because they have no soul.",
                wikilinks=["Idris, The Land of Color"],
                mode="append",
            )
            text = note.read_text(encoding="utf-8")
            self.assertIn("Old text.", text)
            self.assertIn("## Correction (", text)
            self.assertIn("no soul", text)
            self.assertIn("[[Idris, The Land of Color]]", text)


if __name__ == "__main__":
    unittest.main()
