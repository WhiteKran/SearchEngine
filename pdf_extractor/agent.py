"""Tool-choosing PDF extraction agent loop."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from pdf_extractor.llm import LLMError, chat_completion, parse_tool_calls
from pdf_extractor.tools import TOOL_SCHEMAS, ToolEnvironment, format_tool_result
from pdf_extractor.vault_ops import (
    clean_vault,
    front_matter_phase,
    load_checkpoint,
    required_front_matter_path,
    save_checkpoint,
)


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
For archive_unrelated / archive_buffer, path + title are enough; OMIT body so the
stored buffer text is written automatically.
Paths must be vault-relative only, e.g. Credits.md or Races/Dwarves.md — never
absolute Windows paths. read_next_page takes NO arguments: call read_next_page({}).
If the buffer has pages and there is no current page, use archive_buffer (not
archive_unrelated).

Required front-matter recipe (in order) — ONE FILE PER SECTION:
1. Cover.md (optional) then Credits.md at vault root (unconnected).
2. Contents.md at vault root, then suggest_folders_from_contents, then register_contents.
3. Preface.md at vault root (unconnected).
4. ONLY THEN chapter notes under registered folders
   (e.g. Step-by-Step_Characters/Overview.md, Races/Dwarves.md).

HARD RULES:
- Never reuse Credits.md / Contents.md / Preface.md after they are written.
- When page_kind is contents/preface/chapter, archive the previous section first.
- Paths are vault-relative only (Credits.md), never absolute Windows paths.
- Prefer archive path+title only; omit body.

Vault structure rules:
- ONLY create folders returned by register_contents / Contents page.
- Do not invent Lore/ or Guides/ unless Contents lists them.
- Use toc_plan start_page/end_page from suggest/register to know when a chapter ends.
- Chapter hubs live under TOC folders: Races/Race.md, Classes/Class.md.

Page-by-page relatedness workflow:
1. read_next_page
2. Compare to ready buffer / comparison_context
3. keep_related / archive_partial / archive_unrelated
4. At EOF: archive_buffer remainder, write hubs, finish.

Write concrete content taken from the PDF. Do not invent rules or lore.
Only use the provided tool names.
"""

NUDGE_PROMPT = (
    "Continue by calling a tool now. Do not ask clarifying questions. "
    "Follow front-matter order: Credits.md → Contents.md → suggest_folders_from_contents "
    "→ register_contents → Preface.md → chapter folders. "
    "If the buffer is full, archive_unrelated/archive_buffer with path+title only. "
    "At EOF, archive_buffer then finish."
)

ARCHIVE_NUDGE = (
    "Archive NOW with path+title only (omit body). "
    "Use the required_path for the current front_matter_phase. "
    "Never reuse Credits.md after it exists — next files are Contents.md, "
    "Preface.md, then chapter folders from register_contents."
)


def _phase_nudge(env) -> str:
    phase = front_matter_phase(env.written)
    required = required_front_matter_path(phase)
    if phase == "credits":
        return (
            'Front-matter phase=credits. Archive Cover.md or Credits.md only. '
            'When the CREDITS page is done, archive_buffer path="Credits.md". '
            "Do not put Contents/Preface/chapters into Credits.md."
        )
    if phase == "contents":
        return (
            'Front-matter phase=contents. REQUIRED path="Contents.md" next. '
            "Then call suggest_folders_from_contents and register_contents. "
            "Credits.md is locked and cannot be reused."
        )
    if phase == "preface":
        return (
            'Front-matter phase=preface. REQUIRED path="Preface.md". '
            "After that, write chapter pages under registered TOC folders only."
        )
    folders = sorted(env.allowed_folders) or ["(register_contents first)"]
    return (
        "Front-matter complete. Archive each chapter/section to its own file under "
        f"registered folders {folders}. Example: Step-by-Step_Characters/Overview.md. "
        f"required_path={required}."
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
    clean=False,
    resume=False,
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
        chat: Optional injectable chat function for tests.
        verbose: Print live round/tool progress to stderr.
        max_nudges: How many times to re-prompt if the model replies without tools.
        reader: `pypdf`, `ocr`, or `hybrid` (OCR with pypdf fallback on garbled pages).
        dpi: Render DPI when reader uses OCR.
        timeout: Seconds to wait for each chat completion call.
        clean: Delete prior Markdown/checkpoint in the vault before starting.
        resume: Restore cursor/buffer/folders from `_checkpoint.json` if present.

    Returns:
        Payload with status, out_dir, files, rounds, summary, and inspection.
    """
    if clean and resume:
        raise ValueError("Use either clean or resume, not both.")

    pdf_path = Path(pdf_path)
    out_dir = default_out_dir(pdf_path, out_parent).resolve()
    if clean:
        cleaned = clean_vault(out_dir)
        _debug(verbose, f"[extractor] cleaned vault removed={len(cleaned['removed'])}")

    env = ToolEnvironment(pdf_path, out_dir, reader=reader, dpi=dpi)
    resumed = False
    if resume:
        state = load_checkpoint(out_dir)
        if state is None:
            raise ValueError(f"No checkpoint found under {out_dir}")
        env.restore_checkpoint(state)
        resumed = True
        _debug(
            verbose,
            f"[extractor] resumed next_page={env.next_page} "
            f"written={len(env.written)} folders={sorted(env.allowed_folders)}",
        )

    chat_fn = chat or chat_completion
    phase = front_matter_phase(env.written)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"Extract the PDF at {env.pdf_path} into Markdown under {env.out_dir}. "
                f"The PDF has {env.page_count} pages. Reader={env.reader_method}. "
                f"Front-matter phase now: {phase}. "
                "Work page-by-page with read_next_page. "
                "Archive with path+title only whenever possible. "
                + (
                    f"Resumed at page {env.next_page} with {len(env.written)} files already written."
                    if resumed
                    else "Start from the beginning of the PDF."
                )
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
                    "front_matter_phase": front_matter_phase(env.written),
                    "resumed": resumed,
                    "cleaned": bool(clean),
                },
                "available_actions": env.available_tools(),
                "relevant_state": {
                    "written": list(env.written),
                    "files_on_disk": files_now,
                    "buffer_pages": [row["page"] for row in env.buffer],
                    "next_page": env.next_page,
                    "allowed_folders": sorted(env.allowed_folders),
                    "contents_registered": env.contents_registered,
                    "toc_plan": list(env.toc_plan),
                },
                "environment_effects": {
                    "markdown_files_written": files_now,
                    "trace_path": str(trace_path),
                    "checkpoint_path": str(out_dir / "_checkpoint.json"),
                },
                "terminal_condition": status,
            },
        }

    _write_trace(out_dir, snapshot("running"))
    save_checkpoint(out_dir, env.export_checkpoint())
    _debug(verbose, f"[extractor] pdf={env.pdf_path}")
    _debug(verbose, f"[extractor] out_dir={env.out_dir}")
    _debug(verbose, f"[extractor] pages={env.page_count} model={model} reader={env.reader_method}")
    _debug(verbose, f"[extractor] base_url={base_url or '(default/env)'} round_limit={round_limit}")
    _debug(verbose, f"[extractor] tools={', '.join(env.available_tools())}")
    _debug(verbose, f"[extractor] front_matter_phase={phase}")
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
        buffer_full = len(env.buffer) >= 3
        needs_first_file = not env.written and len(env.buffer) >= 2
        just_wrote = any(
            item.get("ok") and str(item.get("tool", "")).startswith("archive")
            for item in round_tools
        )
        if not stop and (buffer_full or needs_first_file or just_wrote):
            phase_msg = _phase_nudge(env)
            _debug(
                verbose,
                f"[round {number}] phase nudge — {front_matter_phase(env.written)} "
                f"files={len(env.written)} buffer={len(env.buffer)}",
            )
            messages.append(
                {
                    "role": "user",
                    "content": f"{ARCHIVE_NUDGE}\n{phase_msg}",
                }
            )
        rounds.append(
            {
                "round": number,
                "available_tools": available,
                "assistant_content": content,
                "tool_calls": round_tools,
                "decision": "finish" if stop else "continue",
                "files_written_so_far": list(env.written),
                "buffer_pages": [row["page"] for row in env.buffer],
                "front_matter_phase": front_matter_phase(env.written),
            }
        )
        _write_trace(out_dir, snapshot("running"))
        save_checkpoint(out_dir, env.export_checkpoint())
        if stop:
            _debug(verbose, f"[round {number}] finish: {summary}")
            break

    payload = snapshot(terminal)
    _write_trace(out_dir, payload)
    save_checkpoint(out_dir, env.export_checkpoint())
    _debug(
        verbose,
        f"[extractor] done status={terminal} files={len(payload['files'])} trace={trace_path}",
    )
    return payload
