"""Tests for the PDF extraction agent tools and mocked tool-calling loop."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from pdf_extractor.agent import default_out_dir, run_extractor
from pdf_extractor.pdf_io import open_pdf, reflow_ocr_data
from pdf_extractor.tools import MAX_BUFFER_PAGES, ToolEnvironment

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_PDF = ROOT / "fixtures" / "pdfs" / "sample_rules.pdf"


class PdfIoTests(unittest.TestCase):
    def test_open_and_read_fixture_pypdf(self):
        source = open_pdf(FIXTURE_PDF, method="pypdf")
        self.assertEqual(source.method, "pypdf")
        self.assertGreaterEqual(source.page_count, 2)
        text = source.page_text(0)
        self.assertIn("Races", text)
        self.assertIn("Dwarves", text)

    def test_unknown_reader_rejected(self):
        with self.assertRaises(ValueError):
            open_pdf(FIXTURE_PDF, method="fax")

    def test_ocr_reader_if_available(self):
        try:
            source = open_pdf(FIXTURE_PDF, method="ocr", dpi=120)
        except ValueError as exc:
            self.skipTest(str(exc))
        self.assertEqual(source.method, "ocr")
        text = source.page_text(0)
        self.assertTrue(text)
        lowered = text.casefold()
        self.assertTrue("race" in lowered or "dwarf" in lowered)
        # Paragraph reflow should keep blank lines between blocks.
        self.assertIn("\n\n", text)

    def test_reflow_ocr_joins_wrapped_lines_and_keeps_paragraphs(self):
        data = {
            "text": ["Dwarves", "are", "stout", "folk.", "Elves", "are", "tall."],
            "conf": ["90", "90", "90", "90", "90", "90", "90"],
            "block_num": ["1", "1", "1", "1", "1", "1", "1"],
            "par_num": ["1", "1", "1", "1", "2", "2", "2"],
            "line_num": ["1", "1", "2", "2", "1", "1", "1"],
            "top": ["10", "10", "28", "28", "70", "70", "70"],
            "height": ["14", "14", "14", "14", "14", "14", "14"],
        }
        text = reflow_ocr_data(data)
        self.assertEqual(
            text,
            "Dwarves are stout folk.\n\nElves are tall.",
        )


class ToolEnvironmentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "sample_rules"
        self.env = ToolEnvironment(FIXTURE_PDF, self.out)
        self.env.register_contents(["Races", "Classes", "Introduction"])

    def tearDown(self):
        self.tmp.cleanup()

    def test_read_next_page_then_keep_related(self):
        first = self.env.read_next_page()
        self.assertEqual(first["page"], 1)
        self.assertIn("Race", first["text"])
        self.env.keep_related(reason="start races section")
        second = self.env.read_next_page()
        self.assertEqual(second["page"], 2)
        self.assertTrue(second["ready"])
        self.assertEqual(second["buffer_pages"], [1])

    def test_archive_partial_keeps_remainder_for_next_page(self):
        self.env.read_next_page()
        self.env.keep_related()
        page2 = self.env.read_next_page()
        split = self.env.archive_partial(
            path="Races/Overview.md",
            title="Races Overview",
            related_body="Earlier race intro from page 1 and start of page 2.",
            remainder="Classes begin here on the same page.",
            hub="Race",
            reason="Topic shifts from races to classes mid-page.",
        )
        self.assertTrue(split["kept_split_remainder"])
        self.assertTrue(split["holds_split_remainder"])
        self.assertEqual(split["buffer_pages"], [page2["page"]])
        self.assertIn("Classes begin here", split["comparison_context"])
        self.assertTrue((self.out / "Races" / "Overview.md").is_file())

        page3 = self.env.read_next_page()
        self.assertTrue(page3["holds_split_remainder"])
        self.assertIn("Classes begin here", page3["comparison_context"])
        self.assertIn("compare", page3["decision_needed"].lower())

    def test_archive_partial_requires_remainder(self):
        self.env.read_next_page()
        self.env.keep_related()
        self.env.read_next_page()
        with self.assertRaises(ValueError):
            self.env.archive_partial(
                path="Races/Overview.md",
                title="Races Overview",
                related_body="Only related text.",
                remainder="   ",
            )

    def test_archive_unrelated_starts_new_buffer(self):
        self.env.read_next_page()
        self.env.keep_related()
        page2 = self.env.read_next_page()
        result = self.env.archive_unrelated(
            path="Races/Intro.md",
            title="Races Intro",
            body="Race overview from page 1.",
            hub="Race",
            reason="Page 2 starts classes.",
        )
        self.assertEqual(result["archived"]["written"], "Races/Intro.md")
        self.assertEqual(result["buffer_pages"], [page2["page"]])
        self.assertFalse(result["holds_split_remainder"])

    def test_archive_buffer_uses_stored_text_when_body_omitted(self):
        first = self.env.read_next_page()
        self.env.keep_related()
        result = self.env.archive_buffer(path="Races/Intro.md", title="Races Intro", hub="Race")
        self.assertTrue(result["used_buffer_text"])
        content = (self.out / "Races" / "Intro.md").read_text(encoding="utf-8")
        self.assertIn(first["text"][:40], content)

    def test_write_hub_and_wikilinks(self):
        self.env.write_page("Races/Dwarves.md", "Dwarves", "Mountain folk.", hub="Race")
        self.env.write_page("Races/Elves.md", "Elves", "Long-lived folk.", hub="Race")
        self.env.write_hub(
            "Races/Race",
            "A race is a playable ancestry from the PDF.",
            ["Dwarves", "Elves"],
        )
        self.env.write_page("Classes/Ranger.md", "Ranger", "Wilderness warrior.", hub="Class")
        self.env.write_page("Classes/Druid.md", "Druid", "Nature magic.", hub="Class")
        self.env.write_hub(
            "Classes/Class",
            "A class is a vocation from the PDF.",
            ["Ranger", "Druid"],
        )
        race = (self.out / "Races" / "Race.md").read_text(encoding="utf-8")
        dwarves = (self.out / "Races" / "Dwarves.md").read_text(encoding="utf-8")
        ranger = (self.out / "Classes" / "Ranger.md").read_text(encoding="utf-8")
        klass = (self.out / "Classes" / "Class.md").read_text(encoding="utf-8")
        self.assertIn("[[Race]]", dwarves)
        self.assertIn("[[Dwarves]]", race)
        self.assertIn("[[Class]]", ranger)
        self.assertIn("[[Ranger]]", klass)

    def test_credits_and_preface_are_root_unconnected(self):
        credits = self.env.write_page("Credits.md", "Credits", "Lead designers.", hub="Race")
        preface = self.env.write_page("Preface.md", "Preface", "Once upon a time.", hub="Race")
        self.assertEqual(credits["written"], "Credits.md")
        self.assertFalse(credits["connected"])
        self.assertEqual(preface["written"], "Preface.md")
        self.assertFalse(preface["connected"])
        credits_text = (self.out / "Credits.md").read_text(encoding="utf-8")
        preface_text = (self.out / "Preface.md").read_text(encoding="utf-8")
        self.assertNotIn("[[Race]]", credits_text)
        self.assertNotIn("[[Race]]", preface_text)

    def test_folder_must_come_from_contents(self):
        with self.assertRaises(ValueError):
            self.env.write_page("Lore/Something.md", "Something", "Nope.")

    def test_finish_requires_empty_buffer(self):
        self.env.read_next_page()
        self.env.keep_related()
        with self.assertRaises(ValueError):
            self.env.finish("done")
        self.env.archive_buffer("Races/Intro.md", "Races Intro", "Buffered text.", hub="Race")
        result = self.env.finish("done")
        self.assertEqual(result["status"], "finished")

    def test_keep_related_rejects_when_buffer_full(self):
        for _ in range(MAX_BUFFER_PAGES):
            self.env.read_next_page()
            self.env.keep_related()
        self.assertEqual(len(self.env.buffer), MAX_BUFFER_PAGES)
        self.env.read_next_page()
        with self.assertRaises(ValueError):
            self.env.keep_related(reason="should fail")


def _tool_message(name, arguments, call_id="call-1"):
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {
                "id": call_id,
                "type": "function",
                "function": {
                    "name": name,
                    "arguments": json.dumps(arguments),
                },
            }
        ],
    }


class MockedAgentTests(unittest.TestCase):
    def test_default_out_dir(self):
        self.assertEqual(
            default_out_dir(Path("books/sample_rules.pdf")),
            Path("extracted") / "sample_rules",
        )

    def test_run_extractor_page_workflow(self):
        script = [
            _tool_message("read_next_page", {}, "c1"),
            _tool_message("keep_related", {"reason": "start"}, "c2"),
            _tool_message("read_next_page", {}, "c3"),
            _tool_message(
                "register_contents",
                {"folders": ["Races", "Classes"]},
                "c4a",
            ),
            _tool_message(
                "archive_partial",
                {
                    "path": "Races/Overview.md",
                    "title": "Races Overview",
                    "related_body": "Race intro.",
                    "remainder": "Class intro starts here.",
                    "hub": "Race",
                },
                "c4",
            ),
            _tool_message("read_next_page", {}, "c5"),
            _tool_message("keep_related", {"reason": "continues class intro"}, "c6"),
            _tool_message(
                "archive_buffer",
                {
                    "path": "Classes/Overview.md",
                    "title": "Classes Overview",
                    "body": "Class intro starts here. More class text.",
                    "hub": "Class",
                },
                "c7",
            ),
            _tool_message(
                "write_hub",
                {
                    "name": "Races/Race",
                    "description": "Playable ancestries.",
                    "members": ["Overview"],
                },
                "c8",
            ),
            _tool_message(
                "write_hub",
                {
                    "name": "Classes/Class",
                    "description": "Player vocations.",
                    "members": ["Overview"],
                },
                "c9",
            ),
            _tool_message("finish", {"summary": "Split remainder kept across pages."}, "c10"),
        ]
        calls = {"i": 0}

        def fake_chat(messages, tools, **kwargs):
            index = calls["i"]
            calls["i"] += 1
            return script[index]

        with tempfile.TemporaryDirectory() as tmp:
            payload = run_extractor(
                FIXTURE_PDF,
                model="mock-model",
                out_parent=Path(tmp),
                chat=fake_chat,
            )
            self.assertEqual(payload["status"], "finished")
            out = Path(payload["out_dir"])
            self.assertTrue((out / "Races" / "Overview.md").is_file())
            self.assertTrue((out / "Classes" / "Overview.md").is_file())
            self.assertIn("Races/Overview.md", payload["files"])

    def test_nudge_when_model_chats_then_recovers(self):
        script = [
            {"role": "assistant", "content": "What would you like to know?"},
            _tool_message("finish", {"summary": "Recovered after nudge."}, "c1"),
        ]
        calls = {"i": 0}

        def fake_chat(messages, tools, **kwargs):
            index = calls["i"]
            calls["i"] += 1
            return script[index]

        with tempfile.TemporaryDirectory() as tmp:
            payload = run_extractor(
                FIXTURE_PDF,
                model="mock-model",
                out_parent=Path(tmp),
                chat=fake_chat,
                max_nudges=2,
            )
            self.assertEqual(payload["status"], "finished")
            self.assertEqual(payload["rounds"][0]["decision"], "nudge_no_tool_call")

    def test_new_run_overwrites_old_extraction_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "sample_rules"
            out.mkdir(parents=True)
            stale = out / "_extraction.json"
            stale.write_text(
                json.dumps({"status": "stale_old_run", "rounds": [{"round": 99}]}) + "\n",
                encoding="utf-8",
            )
            seen = {"statuses": []}

            def fake_chat(messages, tools, **kwargs):
                payload = json.loads(stale.read_text(encoding="utf-8"))
                seen["statuses"].append(payload.get("status"))
                return _tool_message("finish", {"summary": "fresh run"}, "c1")

            payload = run_extractor(
                FIXTURE_PDF,
                model="mock-model",
                out_parent=Path(tmp),
                chat=fake_chat,
            )
            self.assertEqual(payload["status"], "finished")
            self.assertIn("running", seen["statuses"])
            final = json.loads(stale.read_text(encoding="utf-8"))
            self.assertEqual(final["status"], "finished")
            self.assertNotEqual(final.get("rounds", [{}])[0].get("round"), 99)


if __name__ == "__main__":
    unittest.main()
