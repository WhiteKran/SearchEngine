"""Tool-choosing PDF extraction agent loop."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from pdf_extractor.llm import LLMError, chat_completion, parse_tool_calls
from pdf_extractor.tools import TOOL_SCHEMAS, ToolEnvironment, format_tool_result


def _debug(enabled, message, file=sys.stderr):
    """Print a progress line when verbose debugging is on."""
    if not enabled:
        return
    print(message, file=file, flush=True)


def _brief(value, limit=240):
    """Compact JSON-ish preview for debug lines."""
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"

SYSTEM_PROMPT = """You are a PDF-to-Markdown extraction agent for a lore/rules vault.

You MUST use tools every turn until you call finish. Do not ask the user questions.
Do not chat. Decide which tool to call next.

CRITICAL: Markdown files are ONLY created by archive_unrelated, archive_partial,
archive_buffer, or write_hub. keep_related alone writes NOTHING to disk.
The ready buffer holds at most 3 pages — when it is full you MUST archive.
For archive_unrelated / archive_buffer, path + title are enough; body is optional and
defaults to the stored buffer text.

Vault structure rules (required):
1. Credits → Credits.md at vault root. Its own page. No hub links. Unconnected.
2. Preface → Preface.md at vault root. Its own page. No hub links. Unconnected.
3. Contents / Table of Contents → Contents.md at vault root, then call register_contents
   with the folder names taken from that contents page (chapters/parts/sections).
4. ONLY create folders that appear in Contents. Do not invent folders like Lore/ or Guides/
   unless the Contents page lists them.
5. Later pages go under those TOC folders, e.g. Races/Dwarves.md, Classes/Ranger.md,
   Spells/Fireball.md, Introduction/How_to_Play.md.
6. Hubs also live under TOC folders: Races/Race.md, Classes/Class.md — never Credits/Preface hubs.

Front-matter order tip: Cover (optional) → Credits.md → Contents.md + register_contents
→ Preface.md → then chapter content under registered folders.

Page-by-page relatedness workflow (required):
1. Call read_next_page to load exactly one page (blank pages are skipped).
2. Compare that page to the ready buffer / comparison_context.
3. Decide keep_related / archive_partial / archive_unrelated.
4. Repeat until EOF. Archive remainder, write hubs under TOC folders, finish.

Write concrete content taken from the PDF. Do not invent rules or lore that are not in the source.
Only use the provided tool names.
"""

NUDGE_PROMPT = (
    "Continue by calling a tool now. Do not ask clarifying questions. "
    "If the buffer is full or the topic changed, archive_unrelated or archive_partial "
    "so a .md file is written. Use Credits.md / Preface.md / Contents.md at root; "
    "after Contents, call register_contents before any chapter folders. "
    "Otherwise read_next_page or keep_related. At EOF, archive_buffer then finish."
)

ARCHIVE_NUDGE = (
    "The ready buffer is full or no Markdown has been written yet. "
    "Call archive_unrelated or archive_buffer NOW with path and title "
    "(body is optional — buffer text is used automatically). "
    "Front matter: Credits.md, Contents.md, Preface.md at root and unconnected. "
    "Chapter pages only under folders from register_contents. "
    "keep_related will be rejected while the buffer is full."
)


def default_out_dir(pdf_path: Path, out_parent: Path | None = None) -> Path:
    """Resolve extracted/<pdf_stem> (or <out_parent>/<pdf_stem>)."""
    stem = Path(pdf_path).stem
    parent = Path(out_parent) if out_parent is not None else Path("extracted")
    return parent / stem


def _write_trace(out_dir: Path, payload: dict) -> Path:
    """Overwrite extracted/<stem>/_extraction.json with the latest payload."""
    out_dir.mkdir(parents=True, exist_ok=True)
    trace_path = out_dir / "_extraction.json"
    trace_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return trace_path


def run_extractor(
    pdf_path,
    model,
    out_parent=None,
    base_url=None,
    api_key=None,
    round_limit=40,
    chat=None,
    verbose=False,
    max_nudges=3,
    reader="pypdf",
    dpi=200,
    timeout=600,
):
    """Run the tool-using extraction loop and write an inspectable vault.

    Purpose:
        Turn one PDF into a wikilinked Markdown corpus under extracted/<pdf_stem>/.

    Args:
        pdf_path: Source PDF.
        model: Chat model id for the OpenAI-compatible API.
        out_parent: Parent directory (default extracted/); final dir is <out_parent>/<stem>.
        base_url / api_key: Optional API overrides (else env / OpenAI default).
        round_limit: Max tool-call rounds before forced stop.
        chat: Optional injectable chat function for tests (messages, tools, **kwargs) -> message.
        verbose: Print live round/tool progress to stderr.
        max_nudges: How many times to re-prompt if the model replies without tools.
        reader: Page text method — `pypdf` (embedded text) or `ocr` (page images + Tesseract).
        dpi: Render DPI when reader is `ocr`.
        timeout: Seconds to wait for each chat completion call.

    Returns:
        Payload with status, out_dir, files, rounds, summary, and inspection.
    """
    pdf_path = Path(pdf_path)
    out_dir = default_out_dir(pdf_path, out_parent).resolve()
    env = ToolEnvironment(pdf_path, out_dir, reader=reader, dpi=dpi)
    chat_fn = chat or chat_completion
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"Extract the PDF at {env.pdf_path} into Markdown under {env.out_dir}. "
                f"The PDF has {env.page_count} pages. "
                "Work page-by-page with read_next_page. After each page, decide relatedness "
                "with keep_related, archive_partial, or archive_unrelated. "
                "When you split a page, keep the post-split remainder ready for the next page."
            ),
        },
    ]
    rounds = []
    terminal = "round_limit"
    summary = ""
    nudges = 0
    trace_path = out_dir / "_extraction.json"

    def snapshot(status):
        files_now = sorted(
            path.relative_to(out_dir).as_posix()
            for path in out_dir.rglob("*.md")
            if path.is_file()
        )
        return {
            "status": status,
            "pdf": str(env.pdf_path),
            "out_dir": str(out_dir),
            "files": files_now,
            "summary": summary,
            "rounds": rounds,
            "inspection": {
                "percepts": {
                    "pdf": str(env.pdf_path),
                    "page_count": env.page_count,
                    "out_dir": str(out_dir),
                    "model": model,
                    "reader": env.reader_method,
                },
                "available_actions": env.available_tools(),
                "relevant_state": {
                    "written": list(env.written),
                    "files_on_disk": files_now,
                    "buffer_pages": [row["page"] for row in env.buffer],
                    "next_page": env.next_page,
                },
                "environment_effects": {
                    "markdown_files_written": files_now,
                    "trace_path": str(trace_path),
                },
                "terminal_condition": status,
            },
        }

    # Replace any previous run's trace immediately so the file cannot be stale.
    _write_trace(out_dir, snapshot("running"))
    _debug(verbose, f"[extractor] pdf={env.pdf_path}")
    _debug(verbose, f"[extractor] out_dir={env.out_dir}")
    _debug(verbose, f"[extractor] pages={env.page_count} model={model} reader={env.reader_method}")
    _debug(verbose, f"[extractor] base_url={base_url or '(default/env)'} round_limit={round_limit}")
    _debug(verbose, f"[extractor] tools={', '.join(env.available_tools())}")
    _debug(verbose, f"[extractor] reset trace={trace_path}")

    for number in range(1, int(round_limit) + 1):
        available = env.available_tools()
        _debug(verbose, f"[round {number}/{round_limit}] waiting for model to choose a tool…")
        try:
            assistant = chat_fn(
                messages,
                TOOL_SCHEMAS,
                model=model,
                base_url=base_url,
                api_key=api_key,
                timeout=timeout,
            )
        except LLMError as exc:
            terminal = "llm_error"
            summary = str(exc)
            _debug(verbose, f"[round {number}] LLM error: {summary}")
            rounds.append(
                {
                    "round": number,
                    "available_tools": available,
                    "error": summary,
                    "decision": "abort_llm_error",
                }
            )
            break

        messages.append(assistant)
        tool_calls = parse_tool_calls(assistant)
        content = (assistant.get("content") or "").strip()
        if content:
            _debug(verbose, f"[round {number}] assistant: {_brief(content, 400)}")
        if tool_calls:
            requested = ", ".join(name for _call_id, name, _args in tool_calls)
            _debug(verbose, f"[round {number}] model requested tool: {requested}")

        if not tool_calls:
            if nudges < int(max_nudges):
                nudges += 1
                _debug(
                    verbose,
                    f"[round {number}] no tool call — nudge {nudges}/{max_nudges}",
                )
                rounds.append(
                    {
                        "round": number,
                        "available_tools": available,
                        "assistant_content": content,
                        "decision": "nudge_no_tool_call",
                        "nudge": nudges,
                    }
                )
                messages.append({"role": "user", "content": NUDGE_PROMPT})
                continue
            terminal = "no_tool_call"
            summary = content or "Model returned no tool calls."
            _debug(verbose, f"[round {number}] stop: model returned no tool calls")
            rounds.append(
                {
                    "round": number,
                    "available_tools": available,
                    "assistant_content": content,
                    "decision": "stop_without_finish",
                }
            )
            break

        nudges = 0
        round_tools = []
        stop = False
        for call_id, name, args in tool_calls:
            _debug(verbose, f"[round {number}] tool → {name}({_brief(args)})")
            try:
                result = env.dispatch(name, args)
                ok = True
                error = None
            except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
                result = {"error": str(exc)}
                ok = False
                error = str(exc)
            status = "ok" if ok else f"ERROR: {error}"
            _debug(verbose, f"[round {number}] tool ← {name} [{status}] {_brief(result)}")
            if ok and name.startswith("archive"):
                written = None
                if isinstance(result, dict):
                    archived = result.get("archived") or {}
                    written = archived.get("written") if isinstance(archived, dict) else None
                _debug(verbose, f"[round {number}] wrote md: {written or result}")
            round_tools.append(
                {
                    "tool": name,
                    "arguments": args,
                    "ok": ok,
                    "error": error,
                    "result": result,
                }
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "content": format_tool_result(result),
                }
            )
            if name == "finish" and ok:
                terminal = "finished"
                summary = env.finish_summary
                stop = True
        # If the model only keeps pages and never archives, push it to write files.
        buffer_full = len(env.buffer) >= 3
        needs_first_file = not env.written and len(env.buffer) >= 2
        if not stop and (buffer_full or needs_first_file):
            _debug(
                verbose,
                f"[round {number}] archive nudge — files_written={len(env.written)} "
                f"buffer={len(env.buffer)}",
            )
            messages.append({"role": "user", "content": ARCHIVE_NUDGE})
        rounds.append(
            {
                "round": number,
                "available_tools": available,
                "assistant_content": content,
                "tool_calls": round_tools,
                "decision": "finish" if stop else "continue",
                "files_written_so_far": list(env.written),
                "buffer_pages": [row["page"] for row in env.buffer],
            }
        )
        _write_trace(out_dir, snapshot("running"))
        if stop:
            _debug(verbose, f"[round {number}] finish: {summary}")
            break

    payload = snapshot(terminal)
    _write_trace(out_dir, payload)
    _debug(
        verbose,
        f"[extractor] done status={terminal} files={len(payload['files'])} trace={trace_path}",
    )
    return payload
