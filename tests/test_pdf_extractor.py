"""Tests for the PDF extraction agent tools and mocked tool-calling loop."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from pdf_extractor.agent import default_out_dir, run_extractor
from pdf_extractor.pdf_io import open_pdf, page_preview, page_text, reflow_ocr_data
from pdf_extractor.tools import MAX_BUFFER_PAGES, ToolEnvironment, format_tool_result
from pdf_extractor.vault_ops import load_checkpoint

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

    def test_page_text_and_preview_helpers(self):
        source = open_pdf(FIXTURE_PDF, method="pypdf")
        text = page_text(source, 0)
        preview = page_preview(source, 0, limit=40)
        self.assertIn("Race", text)
        self.assertTrue(preview)
        self.assertLessEqual(len(preview), 40)

    def test_hybrid_reader_returns_text(self):
        try:
            source = open_pdf(FIXTURE_PDF, method="hybrid", dpi=120)
        except ValueError as exc:
            self.skipTest(str(exc))
        self.assertEqual(source.method, "hybrid")
        text = source.page_text(0)
        self.assertTrue(text)
        self.assertIn("race", text.casefold())

    def test_hybrid_falls_back_when_ocr_garbled(self):
        from unittest.mock import MagicMock

        from pdf_extractor.pdf_io import HybridSource

        hybrid = HybridSource.__new__(HybridSource)
        hybrid.method = "hybrid"
        hybrid.page_count = 1
        hybrid._cache = {}
        hybrid._ocr = MagicMock()
        hybrid._ocr.page_text.return_value = r"\ | } bie ^ ~ `"
        hybrid._pypdf = MagicMock()
        hybrid._pypdf.page_text.return_value = (
            "A race is a playable ancestry with culture and traits."
        )
        text = HybridSource.page_text(hybrid, 0)
        self.assertIn("ancestry", text)

    def test_reflow_merges_false_paragraph_breaks(self):
        data = {
            "text": ["Dwarves", "are", "stout", "folk", "who", "live", "underground."],
            "conf": ["90"] * 7,
            "block_num": ["1"] * 7,
            "par_num": ["1", "1", "1", "1", "2", "2", "2"],
            "line_num": ["1", "1", "1", "1", "1", "1", "1"],
            "top": ["10", "10", "10", "10", "40", "40", "40"],
            "height": ["14"] * 7,
        }
        text = reflow_ocr_data(data)
        self.assertEqual(text, "Dwarves are stout folk who live underground.")


class ToolEnvironmentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "sample_rules"
        self.env = ToolEnvironment(FIXTURE_PDF, self.out)
        # Pretend front matter is done so chapter-path tests are not coerced.
        self.env.written = ["Credits.md", "Contents.md", "Preface.md"]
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

    def test_archive_partial_defaults_remainder_to_current_page(self):
        self.env.read_next_page()
        self.env.keep_related()
        page2 = self.env.read_next_page()
        result = self.env.archive_partial(
            path="Races/Overview.md",
            title="Races Overview",
            related_body="Only related text.",
            remainder="   ",
        )
        self.assertTrue(result["kept_split_remainder"])
        self.assertIn("Classes", result["comparison_context"])
        self.assertEqual(result["buffer_pages"], [page2["page"]])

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
        fresh = ToolEnvironment(FIXTURE_PDF, self.out / "front")
        credits = fresh.write_page("Credits.md", "Credits", "Lead designers.", hub="Race")
        contents = fresh.write_page(
            "Contents.md",
            "Contents",
            "CHAPTER 2: RACES 17\nCHAPTER 3: CLASSES 45\n",
            hub="Race",
        )
        preface = fresh.write_page("Preface.md", "Preface", "Once upon a time.", hub="Race")
        self.assertEqual(credits["written"], "Credits.md")
        self.assertFalse(credits["connected"])
        self.assertEqual(contents["written"], "Contents.md")
        self.assertEqual(preface["written"], "Preface.md")
        self.assertFalse(preface["connected"])
        credits_text = (fresh.out_dir / "Credits.md").read_text(encoding="utf-8")
        preface_text = (fresh.out_dir / "Preface.md").read_text(encoding="utf-8")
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

    def test_suggest_folders_from_contents(self):
        (self.out / "Contents.md").write_text(
            "# Contents\n\nINTRODUCTION 5\nCHAPTER 2: RACES 17\nCHAPTER 3: CLASSES 45\n",
            encoding="utf-8",
        )
        result = self.env.suggest_folders_from_contents()
        folded = {name.casefold() for name in result["suggested_folders"]}
        self.assertIn("introduction", folded)
        self.assertIn("races", folded)
        self.assertIn("classes", folded)
        races = next(row for row in result["toc_plan"] if row["folder"].casefold() == "races")
        self.assertEqual(races["start_page"], 17)
        self.assertEqual(races["end_page"], 44)

    def test_register_contents_keeps_toc_plan(self):
        fresh = ToolEnvironment(FIXTURE_PDF, self.out / "fresh")
        plan = fresh.suggest_folders_from_contents(
            text="INTRODUCTION 5\nCHAPTER 2: RACES 17\nCHAPTER 3: CLASSES 45\n"
        )
        registered = fresh.register_contents(plan["suggested_folders"])
        self.assertTrue(registered["contents_registered"])
        self.assertTrue(any(row.get("start_page") == 17 for row in registered["toc_plan"]))

    def test_export_and_restore_checkpoint(self):
        self.env.read_next_page()
        self.env.keep_related()
        self.env.toc_plan = [{"folder": "Races", "start_page": 17}]
        state = self.env.export_checkpoint()
        other = ToolEnvironment(FIXTURE_PDF, self.out / "other")
        other.restore_checkpoint(state)
        self.assertEqual(other.next_page, self.env.next_page)
        self.assertEqual(other.buffer[0]["page"], self.env.buffer[0]["page"])
        self.assertEqual(sorted(other.allowed_folders), sorted(self.env.allowed_folders))
        self.assertEqual(other.toc_plan[0]["start_page"], 17)

    def test_add_wikilink_and_viewer_status(self):
        self.env.write_page("Races/Dwarves.md", "Dwarves", "Mountain folk.")
        changed = self.env.add_wikilink("Races/Dwarves.md", "Race")
        self.assertTrue(changed["changed"])
        again = self.env.add_wikilink("Races/Dwarves.md", "Race")
        self.assertFalse(again["changed"])
        sectioned = self.env.add_wikilink("Races/Dwarves.md", "Elves", section="See also")
        self.assertTrue(sectioned["changed"])
        status = self.env.viewer_status()
        self.assertEqual(status["front_matter_phase"], "chapters")
        self.assertTrue(status["contents_registered"])

    def test_archive_unrelated_defaults_body_from_buffer(self):
        first = self.env.read_next_page()
        self.env.keep_related()
        self.env.read_next_page()
        result = self.env.archive_unrelated(
            path="Races/Intro.md",
            title="Races Intro",
            hub="Race",
            reason="topic change",
        )
        self.assertTrue(result["used_buffer_text"])
        content = (self.out / "Races" / "Intro.md").read_text(encoding="utf-8")
        self.assertIn(first["text"][:40], content)

    def test_list_and_read_output_files(self):
        self.env.write_page("Races/Dwarves.md", "Dwarves", "Mountain folk.")
        listed = self.env.list_output_files()
        self.assertIn("Races/Dwarves.md", listed["files"])
        read = self.env.read_output_file("Races/Dwarves.md")
        self.assertIn("Mountain folk", read["content"])

    def test_dispatch_unknown_tool_raises(self):
        with self.assertRaises(ValueError):
            self.env.dispatch("not_a_tool", {})

    def test_dispatch_ignores_invented_kwargs(self):
        result = self.env.dispatch(
            "read_next_page",
            {
                "path": "D:/Senior_Year/CS-4300/Final/extracted/Player's Handbook/Credits.md",
                "title": "Credits",
                "reason": "first page",
            },
        )
        self.assertEqual(result["page"], 1)

    def test_absolute_credits_path_coerced_to_root(self):
        fresh = ToolEnvironment(FIXTURE_PDF, self.out / "abs")
        fresh.read_next_page()
        fresh.keep_related()
        result = fresh.dispatch(
            "archive_unrelated",
            {
                "path": "D:/Senior_Year/CS-4300/Final/extracted/Player's Handbook/Credits.md",
                "title": "Credits",
            },
        )
        written = result["archived"]["written"]
        self.assertIn(written, {"Credits.md", "Cover.md"})
        self.assertTrue((fresh.out_dir / written).is_file())

    def test_phase_coerces_credits_dump_to_contents(self):
        fresh = ToolEnvironment(FIXTURE_PDF, self.out / "phased")
        (fresh.out_dir / "Credits.md").write_text("# Credits\n\nDesigners.\n", encoding="utf-8")
        fresh.written = ["Credits.md"]
        fresh.buffer = [{"page": 4, "text": "CONTENTS\n\nCHAPTER 2: RACES 17\nCHAPTER 3: CLASSES 45\n"}]
        result = fresh.archive_buffer(path="Credits.md", title="Credits")
        self.assertEqual(result["archived"]["written"], "Contents.md")
        self.assertTrue((fresh.out_dir / "Contents.md").is_file())
        self.assertTrue(fresh.contents_registered)
        self.assertTrue(any(name.casefold() == "races" for name in fresh.allowed_folders))

    def test_locked_credits_after_front_matter(self):
        fresh = ToolEnvironment(FIXTURE_PDF, self.out / "locked")
        fresh.written = ["Credits.md", "Contents.md", "Preface.md"]
        fresh.register_contents(["Races", "Step-by-Step_Characters"])
        with self.assertRaises(ValueError):
            fresh.write_page("Credits.md", "Credits", "Nope.")
        page = fresh.write_page(
            "Step-by-Step_Characters/Overview.md",
            "Overview",
            "Create a character.",
        )
        self.assertEqual(page["written"], "Step-by-Step_Characters/Overview.md")

    def test_format_tool_result_truncates_large_payloads(self):
        huge = {"text": "x" * 20000}
        text = format_tool_result(huge)
        self.assertIn("truncated", text.casefold())
        self.assertLess(len(text), 20000)
        small = format_tool_result({"ok": True})
        self.assertIn("ok", small)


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

    def test_clean_removes_old_markdown(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "sample_rules"
            (out / "Lore").mkdir(parents=True)
            (out / "Lore" / "Old.md").write_text("# old\n", encoding="utf-8")

            def fake_chat(messages, tools, **kwargs):
                return _tool_message("finish", {"summary": "cleaned"}, "c1")

            payload = run_extractor(
                FIXTURE_PDF,
                model="mock-model",
                out_parent=Path(tmp),
                chat=fake_chat,
                clean=True,
            )
            self.assertEqual(payload["status"], "finished")
            self.assertFalse((out / "Lore" / "Old.md").exists())
            self.assertTrue(payload["inspection"]["percepts"]["cleaned"])

    def test_resume_from_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "sample_rules"
            out.mkdir(parents=True)
            (out / "Credits.md").write_text("# Credits\n", encoding="utf-8")
            env = ToolEnvironment(FIXTURE_PDF, out)
            env.written = ["Credits.md"]
            env.next_page = 3
            env.register_contents(["Races"])
            from pdf_extractor.vault_ops import save_checkpoint

            save_checkpoint(out, env.export_checkpoint())
            seen = {"next": None}

            def fake_chat(messages, tools, **kwargs):
                checkpoint = load_checkpoint(out)
                seen["next"] = checkpoint["next_page"]
                return _tool_message("finish", {"summary": "resumed"}, "c1")

            payload = run_extractor(
                FIXTURE_PDF,
                model="mock-model",
                out_parent=Path(tmp),
                chat=fake_chat,
                resume=True,
            )
            self.assertEqual(payload["status"], "finished")
            self.assertEqual(seen["next"], 3)
            self.assertTrue(payload["inspection"]["percepts"]["resumed"])
            self.assertEqual(payload["inspection"]["percepts"]["front_matter_phase"], "contents")

    def test_clean_and_resume_are_mutually_exclusive(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                run_extractor(
                    FIXTURE_PDF,
                    model="mock-model",
                    out_parent=Path(tmp),
                    chat=lambda *a, **k: _tool_message("finish", {"summary": "x"}, "c1"),
                    clean=True,
                    resume=True,
                )

    def test_resume_without_checkpoint_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                run_extractor(
                    FIXTURE_PDF,
                    model="mock-model",
                    out_parent=Path(tmp),
                    chat=lambda *a, **k: _tool_message("finish", {"summary": "x"}, "c1"),
                    resume=True,
                )


class CliTests(unittest.TestCase):
    def test_cli_requires_model(self):
        from pdf_extractor.__main__ import main

        with self.assertRaises(SystemExit):
            main([str(FIXTURE_PDF)])

    def test_cli_rejects_clean_with_resume(self):
        from pdf_extractor.__main__ import main

        with self.assertRaises(SystemExit):
            main(
                [
                    str(FIXTURE_PDF),
                    "--model",
                    "mock",
                    "--clean",
                    "--resume",
                ]
            )

    def test_cli_runs_with_mocked_extractor(self):
        from pdf_extractor import __main__ as cli

        with tempfile.TemporaryDirectory() as tmp:
            payload = {
                "status": "finished",
                "out_dir": str(Path(tmp) / "sample_rules"),
                "files": ["Credits.md"],
                "summary": "ok",
            }

            def fake_run(*args, **kwargs):
                self.assertTrue(kwargs.get("clean"))
                self.assertEqual(kwargs.get("reader"), "hybrid")
                return payload

            original = cli.run_extractor
            cli.run_extractor = fake_run
            try:
                code = cli.main(
                    [
                        str(FIXTURE_PDF),
                        "--model",
                        "mock",
                        "--out",
                        tmp,
                        "--reader",
                        "hybrid",
                        "--clean",
                        "--quiet",
                    ]
                )
            finally:
                cli.run_extractor = original
            self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
