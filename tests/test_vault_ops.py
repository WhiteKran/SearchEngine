"""Tests for vault cleanup, checkpointing, Contents parsing, and quality helpers."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from pdf_extractor.vault_ops import (
    checkpoint_path,
    choose_better_text,
    clean_vault,
    front_matter_phase,
    load_checkpoint,
    looks_garbled,
    parse_contents_folders,
    parse_contents_plan,
    save_checkpoint,
)


class LooksGarbledTests(unittest.TestCase):
    def test_clean_prose_is_not_garbled(self):
        text = "Dwarves are stout mountain folk known for craftsmanship and resilience."
        self.assertFalse(looks_garbled(text))

    def test_cover_noise_is_garbled(self):
        text = r"\ | } bie \ Everything ^ ~ ` / { }"
        self.assertTrue(looks_garbled(text))

    def test_empty_is_garbled(self):
        self.assertTrue(looks_garbled(""))
        self.assertTrue(looks_garbled("   "))


class ChooseBetterTextTests(unittest.TestCase):
    def test_prefers_clean_primary(self):
        text, which = choose_better_text(
            "A race is a playable ancestry with culture and traits.",
            r"\ | } bie",
        )
        self.assertEqual(which, "primary")
        self.assertIn("race", text.casefold())

    def test_falls_back_when_primary_garbled(self):
        text, which = choose_better_text(
            r"\ | } bie",
            "A race is a playable ancestry with culture and traits.",
        )
        self.assertEqual(which, "fallback")
        self.assertIn("ancestry", text)

    def test_both_garbled_prefers_longer(self):
        text, which = choose_better_text(r"\ | }", r"\ | } bie more noise here")
        self.assertEqual(which, "fallback")
        self.assertGreater(len(text), 5)


class ParseContentsFoldersTests(unittest.TestCase):
    def test_extracts_chapter_and_appendix_folders(self):
        text = """
CONTENTS
PREFACE 4
INTRODUCTION
Worlds of Adventure
CHAPTER 2: RACES 17
Dwarf
CHAPTER 3: CLASSES 45
APPENDIX A: CONDITIONS 290
"""
        folders = parse_contents_folders(text)
        folded = {name.casefold() for name in folders}
        self.assertIn("introduction", folded)
        self.assertIn("races", folded)
        self.assertIn("classes", folded)
        self.assertIn("conditions", folded)
        self.assertNotIn("preface", folded)
        self.assertNotIn("contents", folded)

    def test_parse_contents_plan_includes_page_ranges(self):
        text = """
CONTENTS
PREFACE 4
INTRODUCTION 5
CHAPTER 2: RACES 17
CHAPTER 3: CLASSES 45
APPENDIX A: CONDITIONS 290
"""
        plan = parse_contents_plan(text)
        by_folder = {entry["folder"].casefold(): entry for entry in plan}
        self.assertEqual(by_folder["races"]["start_page"], 17)
        self.assertEqual(by_folder["races"]["end_page"], 44)
        self.assertEqual(by_folder["classes"]["start_page"], 45)
        self.assertEqual(by_folder["conditions"]["start_page"], 290)
        self.assertNotIn("preface", by_folder)


class FrontMatterPhaseTests(unittest.TestCase):
    def test_phase_progression(self):
        self.assertEqual(front_matter_phase([]), "credits")
        self.assertEqual(front_matter_phase(["Credits.md"]), "contents")
        self.assertEqual(front_matter_phase(["Credits.md", "Contents.md"]), "preface")
        self.assertEqual(
            front_matter_phase(["Credits.md", "Contents.md", "Preface.md"]),
            "chapters",
        )


class CleanAndCheckpointTests(unittest.TestCase):
    def test_clean_vault_removes_markdown_and_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "book"
            (out / "Lore").mkdir(parents=True)
            (out / "Credits.md").write_text("# Credits\n", encoding="utf-8")
            (out / "Lore" / "Old.md").write_text("# Old\n", encoding="utf-8")
            (out / "_checkpoint.json").write_text("{}\n", encoding="utf-8")
            (out / "_extraction.json").write_text('{"status":"old"}\n', encoding="utf-8")
            result = clean_vault(out)
            self.assertFalse((out / "Credits.md").exists())
            self.assertFalse((out / "Lore" / "Old.md").exists())
            self.assertFalse((out / "_checkpoint.json").exists())
            self.assertTrue((out / "_extraction.json").exists())
            self.assertIn("Credits.md", result["removed"])

    def test_save_and_load_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            state = {"next_page": 12, "written": ["Credits.md"], "buffer": []}
            path = save_checkpoint(out, state)
            self.assertTrue(path.is_file())
            loaded = load_checkpoint(out)
            self.assertEqual(loaded["next_page"], 12)
            self.assertEqual(loaded["written"], ["Credits.md"])

    def test_load_missing_checkpoint_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(load_checkpoint(Path(tmp)))

    def test_checkpoint_path_name(self):
        path = checkpoint_path(Path("extracted") / "book")
        self.assertEqual(path.name, "_checkpoint.json")


if __name__ == "__main__":
    unittest.main()
