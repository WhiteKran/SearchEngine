"""Tool schemas and implementations for the PDF extraction agent."""

from __future__ import annotations

import inspect
import json
import re
from pathlib import Path

from pdf_extractor import pdf_io
from pdf_extractor.vault_ops import (
    detect_page_kind,
    front_matter_phase,
    parse_contents_folders,
    parse_contents_plan,
    required_front_matter_path,
)

WIKI = re.compile(r"!?\[\[([^\]\n]+)\]\]")

MAX_TOOL_RESULT_CHARS = 10000
BUFFER_PREVIEW_CHARS = 500
# Keep model context small; full page text stays in the environment buffer.
MODEL_PAGE_TEXT_CHARS = 2500
# Force archives so Markdown files get written instead of endless keep_related.
MAX_BUFFER_PAGES = 3
# Front-matter pages live at vault root and stay unconnected.
ROOT_STANDALONE = {"credits.md", "preface.md", "contents.md", "cover.md"}

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "viewer_status",
            "description": (
                "Show PDF cursor, whether a previous page is kept ready, and a short "
                "preview of the relatedness buffer."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_next_page",
            "description": (
                "Read exactly one unread PDF page and advance the cursor. "
                "Compare it to the ready buffer, then call keep_related, "
                "archive_unrelated, or archive_partial."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "keep_related",
            "description": (
                "The whole current page continues the same topic as the ready buffer. "
                f"Append it to the buffer (max {MAX_BUFFER_PAGES} pages). "
                "When the buffer is full, or the topic changes, archive to write a .md file."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {
                        "type": "string",
                        "description": "Short note on why the page is related.",
                    }
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "archive_unrelated",
            "description": (
                "The current page is completely unrelated to the ready buffer. "
                "Archive the buffer into a Markdown note, then start a new buffer "
                "with only the current page."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative .md path for the archived note.",
                    },
                    "title": {"type": "string"},
                    "body": {
                        "type": "string",
                        "description": (
                            "Optional Markdown body. If omitted, the ready buffer text "
                            "is written automatically."
                        ),
                    },
                    "hub": {
                        "type": "string",
                        "description": "Optional hub wikilink target, e.g. Race or Class.",
                    },
                    "reason": {
                        "type": "string",
                        "description": "Why the current page is unrelated.",
                    },
                },
                "required": ["path", "title"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "archive_partial",
            "description": (
                "The current page is only partly related. Archive the ready buffer plus "
                "the related prefix of the current page. The unrelated remainder of this "
                "split page STAYS in the ready buffer as comparison context for the next page."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative .md path for the archived related section.",
                    },
                    "title": {"type": "string"},
                    "related_body": {
                        "type": "string",
                        "description": (
                            "Optional. Text to archive; defaults to the ready buffer text."
                        ),
                    },
                    "remainder": {
                        "type": "string",
                        "description": (
                            "Optional. Defaults to the full current page text kept ready "
                            "for the next comparison."
                        ),
                    },
                    "hub": {
                        "type": "string",
                        "description": "Optional hub wikilink target.",
                    },
                    "reason": {
                        "type": "string",
                        "description": "Where the topic split and why.",
                    },
                },
                "required": ["path", "title"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "archive_buffer",
            "description": (
                "Archive the ready buffer into a Markdown note without requiring a "
                "current page (use at end of PDF or after a clean section break). "
                "If body is omitted, the ready buffer text is written automatically."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "title": {"type": "string"},
                    "body": {
                        "type": "string",
                        "description": "Optional. Defaults to the ready buffer text.",
                    },
                    "hub": {"type": "string"},
                },
                "required": ["path", "title"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "register_contents",
            "description": (
                "After archiving the Contents/TOC page, register the folder names that "
                "appear in it. Only these folders may be created afterward. "
                "Credits.md, Preface.md, and Contents.md stay at vault root and unconnected."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "folders": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "Top-level folder names from the contents page, e.g. "
                            '["Introduction", "Races", "Classes", "Equipment", "Spells"].'
                        ),
                    },
                    "notes": {
                        "type": "string",
                        "description": "Optional short note about how the TOC was interpreted.",
                    },
                },
                "required": ["folders"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "suggest_folders_from_contents",
            "description": (
                "Parse Contents.md (or provided text) and suggest folder names for "
                "register_contents. Prefer calling this right after archiving Contents.md."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {
                        "type": "string",
                        "description": "Optional Contents text. Defaults to Contents.md on disk.",
                    }
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_output_files",
            "description": "List Markdown files already written under the output vault.",
            "parameters": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_output_file",
            "description": "Read an existing Markdown file from the output vault.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative path under the output vault.",
                    }
                },
                "required": ["path"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_hub",
            "description": (
                "Write or update a hub page under a Contents folder "
                "(e.g. Races/Race.md, Classes/Class.md) with an umbrella description "
                "from the PDF and a Members list of child wikilinks."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "Hub path under a TOC folder, e.g. Races/Race or Classes/Class.",
                    },
                    "description": {
                        "type": "string",
                        "description": "Umbrella description pulled from the PDF.",
                    },
                    "members": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Child page titles to list as [[wikilinks]].",
                    },
                },
                "required": ["name", "description", "members"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_wikilink",
            "description": (
                "Ensure a [[target]] wikilink appears in a vault file without rewriting "
                "the whole body."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "target": {"type": "string"},
                    "section": {"type": "string"},
                },
                "required": ["path", "target"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish",
            "description": (
                "End extraction. Archive any remaining buffer first with archive_buffer "
                "unless it is empty."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "summary": {
                        "type": "string",
                        "description": "Human-readable summary of the extraction.",
                    }
                },
                "required": ["summary"],
                "additionalProperties": False,
            },
        },
    },
]


def _coerce_vault_path(out_dir: Path, raw: str) -> str:
    """Turn absolute / Windows / vault-prefixed paths into vault-relative .md paths.

    Local models often pass full filesystem paths; keep only the vault-relative part.
    """
    text = (raw or "").strip().replace("\\", "/")
    if not text:
        raise ValueError("path is required")
    out_posix = out_dir.resolve().as_posix().rstrip("/")
    # Strip drive-letter absolute paths that already point inside the vault.
    lower = text.casefold()
    out_lower = out_posix.casefold()
    if lower.startswith(out_lower + "/"):
        text = text[len(out_posix) + 1 :]
    elif "extracted/" in lower:
        text = text.split("extracted/", 1)[1]
        # Drop the pdf-stem folder if present: Player's_Handbook/Credits.md -> Credits.md
        parts = [part for part in text.split("/") if part]
        if len(parts) >= 2 and parts[0].replace(" ", "_").casefold() == out_dir.name.replace(
            " ", "_"
        ).casefold():
            text = "/".join(parts[1:])
        else:
            text = "/".join(parts)
    # Bare absolute paths with a drive letter: use the final filename/folder+file.
    if re.match(r"^[A-Za-z]:/", text) or text.startswith("/"):
        name = Path(text).name
        parent = Path(text).parent.name
        if parent and parent.casefold() not in {
            out_dir.name.casefold(),
            "",
            ".",
        }:
            # Keep one folder + file when it looks like Races/Dwarves.md
            text = f"{parent}/{name}"
        else:
            text = name
    text = text.lstrip("/")
    if not text.casefold().endswith(".md"):
        text = text + ".md"
    # Front-matter pages must stay at vault root even if the model nested them.
    basename = Path(text).name
    if basename.casefold() in ROOT_STANDALONE:
        return basename
    return text


def _safe_rel(out_dir: Path, relative: str) -> Path:
    """Resolve a relative vault path and reject escapes outside out_dir."""
    relative = _coerce_vault_path(out_dir, relative)
    target = (out_dir / relative).resolve()
    if not target.is_relative_to(out_dir.resolve()):
        raise ValueError(f"Path escapes output vault: {relative}")
    return target


def _has_wikilink(text: str, target: str) -> bool:
    wanted = target.casefold()
    for match in WIKI.findall(text):
        href, _, _ = match.partition("|")
        name = href.split("#", 1)[0].strip()
        if name.casefold() == wanted or Path(name).stem.casefold() == wanted:
            return True
    return False


def _preview(text: str, limit: int = BUFFER_PREVIEW_CHARS) -> str:
    compact = " ".join((text or "").split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1] + "…"


class ToolEnvironment:
    """Page-cursor viewer with a relatedness buffer for one extraction run."""

    def __init__(self, pdf_path: Path, out_dir: Path, reader: str = "pypdf", dpi: int = 200):
        self.pdf_path = Path(pdf_path).resolve()
        self.out_dir = Path(out_dir).resolve()
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.source = pdf_io.open_pdf(self.pdf_path, method=reader, dpi=dpi)
        self.reader_method = self.source.method
        self.page_count = self.source.page_count
        self.finished = False
        self.finish_summary = ""
        self.written = []
        # 1-based index of the next page to read.
        self.next_page = 1
        # Pages kept ready as one related span: [{page, text}, ...]
        self.buffer = []
        # Latest unread decision page (not yet kept/archived).
        self.current = None
        # Folder names allowed from the Contents page (empty until registered).
        self.allowed_folders = set()
        self.contents_registered = False
        # Optional TOC guidance: [{folder, start_page, end_page?, label}, ...]
        self.toc_plan = []

    def available_tools(self):
        return [schema["function"]["name"] for schema in TOOL_SCHEMAS]

    def export_checkpoint(self) -> dict:
        """Serializable viewer state for --resume."""
        return {
            "pdf": str(self.pdf_path),
            "reader": self.reader_method,
            "next_page": self.next_page,
            "buffer": list(self.buffer),
            "current": self.current,
            "allowed_folders": sorted(self.allowed_folders),
            "contents_registered": self.contents_registered,
            "toc_plan": list(self.toc_plan),
            "written": list(self.written),
            "finished": self.finished,
            "finish_summary": self.finish_summary,
        }

    def restore_checkpoint(self, state: dict):
        """Restore viewer state from a checkpoint dict."""
        if not state:
            raise ValueError("Checkpoint is empty.")
        checkpoint_pdf = Path(state.get("pdf", "")).resolve()
        if checkpoint_pdf and checkpoint_pdf != self.pdf_path:
            raise ValueError(
                f"Checkpoint PDF {checkpoint_pdf} does not match current PDF {self.pdf_path}."
            )
        self.next_page = int(state.get("next_page") or 1)
        self.buffer = list(state.get("buffer") or [])
        self.current = state.get("current")
        self.allowed_folders = set(state.get("allowed_folders") or [])
        self.contents_registered = bool(state.get("contents_registered"))
        self.toc_plan = list(state.get("toc_plan") or [])
        self.written = list(state.get("written") or [])
        self.finished = bool(state.get("finished"))
        self.finish_summary = state.get("finish_summary") or ""

    def dispatch(self, name: str, arguments: dict):
        handlers = {
            "viewer_status": self.viewer_status,
            "read_next_page": self.read_next_page,
            "keep_related": self.keep_related,
            "archive_unrelated": self.archive_unrelated,
            "archive_partial": self.archive_partial,
            "archive_buffer": self.archive_buffer,
            "register_contents": self.register_contents,
            "suggest_folders_from_contents": self.suggest_folders_from_contents,
            "list_output_files": self.list_output_files,
            "read_output_file": self.read_output_file,
            "write_hub": self.write_hub,
            "add_wikilink": self.add_wikilink,
            "finish": self.finish,
        }
        if name not in handlers:
            raise ValueError(f"Unknown tool: {name}")
        handler = handlers[name]
        # Small local models invent extra kwargs; keep only declared parameters.
        accepted = {
            key
            for key, param in inspect.signature(handler).parameters.items()
            if key != "self" and param.kind in (
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                inspect.Parameter.KEYWORD_ONLY,
            )
        }
        cleaned = {key: value for key, value in (arguments or {}).items() if key in accepted}
        return handler(**cleaned)

    def _normalize_folder(self, name: str) -> str:
        cleaned = (name or "").strip().replace("\\", "/").strip("/")
        cleaned = cleaned.replace(" ", "_")
        return cleaned

    def _validate_write_path(self, relative: str) -> str:
        """Allow root standalone pages, or paths under Contents-registered folders.

        Small local models keep passing Credits.md for everything; during front-matter
        phases we coerce to the required next file instead of trusting the model path.
        """
        relative = _coerce_vault_path(self.out_dir, relative)
        phase = front_matter_phase(self.written)
        written_names = {Path(item).name.casefold() for item in self.written}
        parts = Path(relative).parts
        name = parts[-1].casefold() if parts else ""

        if phase in {"credits", "contents", "preface"}:
            # Allow chapter folder paths once TOC folders are registered (tests / resume),
            # but still coerce root dumps to the required front-matter file.
            if self.contents_registered and len(parts) > 1:
                pass  # fall through to folder validation below
            else:
                if phase == "credits":
                    buf = self._buffer_text()
                    # Cover/title art must not become Credits.md.
                    if name == "cover.md" or (
                        buf
                        and detect_page_kind(buf) == "cover"
                        and "credits.md" not in written_names
                    ):
                        return "Cover.md"
                    return "Credits.md"
                if phase == "contents":
                    return "Contents.md"
                return "Preface.md"

        # Chapters phase: refuse reusing locked front-matter dump files.
        if name in ROOT_STANDALONE:
            folders = sorted(self.allowed_folders) or ["(call register_contents first)"]
            raise ValueError(
                f"{Path(relative).name} is locked after front matter. "
                f"Archive under a registered folder such as "
                f"Step-by-Step_Characters/Overview.md. Allowed: {folders}."
            )
        if len(parts) == 1:
            if self.contents_registered:
                return relative
            raise ValueError(
                "Write under a registered Contents folder, e.g. "
                "Step-by-Step_Characters/Overview.md."
            )
        folder = self._normalize_folder(parts[0])
        if not self.contents_registered:
            raise ValueError(
                "Cannot create folders until Contents.md is archived "
                "(folders auto-register from the TOC)."
            )
        allowed = {self._normalize_folder(item) for item in self.allowed_folders}
        allowed_cf = {item.casefold(): item for item in allowed}
        if folder.casefold() not in allowed_cf:
            raise ValueError(
                f"Folder {parts[0]!r} is not in the Contents map. "
                f"Allowed folders: {sorted(allowed) or '(none)'}."
            )
        canon = allowed_cf[folder.casefold()]
        rest = "/".join(parts[1:])
        return f"{canon}/{rest}"

    def _after_write(self, relative: str) -> dict:
        """Auto-seed TOC folders when Contents.md is first archived."""
        extra = {}
        if Path(relative).name.casefold() != "contents.md":
            return extra
        try:
            suggestion = self.suggest_folders_from_contents()
            extra["suggested_folders"] = suggestion.get("suggested_folders")
            extra["toc_plan"] = suggestion.get("toc_plan")
            folders = suggestion.get("suggested_folders") or []
            if folders and not self.contents_registered:
                registered = self.register_contents(folders, notes="auto from Contents.md")
                extra["auto_registered"] = registered
                extra["next"] = (
                    "Contents.md archived and folders registered. "
                    "Next archive Preface.md, then chapter pages under "
                    f"{registered['allowed_folders']}."
                )
        except (OSError, ValueError, FileNotFoundError) as exc:
            extra["suggest_error"] = str(exc)
        return extra

    def _buffer_text(self) -> str:
        return "\n\n".join(row["text"] for row in self.buffer if row.get("text"))

    def _buffer_snapshot(self):
        pages = [row["page"] for row in self.buffer]
        text = self._buffer_text()
        holds_split = any(row.get("split_remainder") for row in self.buffer)
        return {
            "ready": bool(self.buffer),
            "buffer_pages": pages,
            "buffer_page_count": len(pages),
            "buffer_preview": _preview(text),
            "buffer_chars": len(text),
            "holds_split_remainder": holds_split,
            "comparison_context": _preview(text),
        }

    @staticmethod
    def _model_page_text(text: str) -> dict:
        full = text or ""
        if len(full) <= MODEL_PAGE_TEXT_CHARS:
            return {"text": full, "text_chars": len(full), "text_truncated": False}
        return {
            "text": full[:MODEL_PAGE_TEXT_CHARS]
            + "\n… [truncated for model context; full page text is kept for archive]",
            "text_chars": len(full),
            "text_truncated": True,
        }

    def _require_current(self):
        if self.current is None:
            raise ValueError(
                "No current page. Call read_next_page first, then decide relatedness."
            )
        return self.current

    def viewer_status(self):
        current = None
        if self.current is not None:
            current = {
                "page": self.current["page"],
                "preview": _preview(self.current["text"]),
                "chars": len(self.current["text"] or ""),
            }
        return {
            "page_count": self.page_count,
            "reader": self.reader_method,
            "next_page": self.next_page if self.next_page <= self.page_count else None,
            "eof": self.next_page > self.page_count,
            "current": current,
            "contents_registered": self.contents_registered,
            "allowed_folders": sorted(self.allowed_folders),
            "toc_plan": list(self.toc_plan),
            "front_matter_phase": front_matter_phase(self.written),
            **self._buffer_snapshot(),
            "files_written": list(self.written),
        }

    def suggest_folders_from_contents(self, text: str | None = None):
        source_text = (text or "").strip()
        source = "argument"
        if not source_text:
            contents_path = self.out_dir / "Contents.md"
            if not contents_path.is_file():
                raise FileNotFoundError(
                    "Contents.md not found. Archive Contents.md first, or pass text=..."
                )
            source_text = contents_path.read_text(encoding="utf-8")
            source = "Contents.md"
        plan = parse_contents_plan(source_text)
        folders = [entry["folder"] for entry in plan] or parse_contents_folders(source_text)
        self.toc_plan = plan
        return {
            "source": source,
            "suggested_folders": folders,
            "toc_plan": plan,
            "next": (
                "Call register_contents with suggested_folders. "
                "Use toc_plan start_page/end_page to decide when a chapter ends "
                "and archive into that folder (path+title only; omit body)."
            ),
        }

    def register_contents(self, folders: list | None = None, notes: str | None = None):
        names = []
        for item in folders or []:
            normalized = self._normalize_folder(str(item))
            if normalized and normalized.casefold() + ".md" not in ROOT_STANDALONE:
                names.append(normalized)
        if not names and self.toc_plan:
            names = [
                self._normalize_folder(str(entry.get("folder", "")))
                for entry in self.toc_plan
                if entry.get("folder")
            ]
            names = [name for name in names if name]
        if not names:
            raise ValueError(
                "register_contents requires at least one folder name from the Contents page "
                "(or call suggest_folders_from_contents first)."
            )
        self.allowed_folders = set(names)
        self.contents_registered = True
        if not self.toc_plan:
            self.toc_plan = [{"folder": name, "label": name} for name in names]
        else:
            # Keep only plan rows that match registered folders.
            allowed_cf = {name.casefold() for name in names}
            filtered = [
                entry for entry in self.toc_plan if entry.get("folder", "").casefold() in allowed_cf
            ]
            missing = [
                name
                for name in names
                if name.casefold() not in {entry.get("folder", "").casefold() for entry in filtered}
            ]
            self.toc_plan = filtered + [{"folder": name, "label": name} for name in missing]
        return {
            "contents_registered": True,
            "allowed_folders": sorted(self.allowed_folders),
            "toc_plan": list(self.toc_plan),
            "notes": (notes or "").strip() or None,
            "next": (
                "Create pages only under these folders, guided by toc_plan page ranges. "
                "Credits.md and Preface.md stay at vault root with no hub links. "
                "Prefer archive path+title only (omit body)."
            ),
        }

    def read_next_page(self):
        if self.current is not None:
            raise ValueError(
                "Current page is still pending a relatedness decision. "
                "Call keep_related, archive_unrelated, or archive_partial first."
            )
        skipped = []
        while self.next_page <= self.page_count:
            page = self.next_page
            text = self.source.page_text(page - 1)
            self.next_page = page + 1
            if text.strip():
                kind = detect_page_kind(text)
                self.current = {"page": page, "text": text, "page_kind": kind}
                buffer_full = len(self.buffer) >= MAX_BUFFER_PAGES
                phase = front_matter_phase(self.written)
                required = required_front_matter_path(phase)
                decision = self._decision_for_page(kind, phase, required, buffer_full)
                return {
                    "eof": False,
                    "page": page,
                    "page_kind": kind,
                    "front_matter_phase": phase,
                    "required_path": required,
                    **self._model_page_text(text),
                    "page_count": self.page_count,
                    "pages_remaining": max(0, self.page_count - page),
                    "skipped_blank_pages": skipped,
                    "buffer_full": buffer_full,
                    **self._buffer_snapshot(),
                    "decision_needed": decision,
                }
            skipped.append(page)
        return {
            "eof": True,
            "page_count": self.page_count,
            "skipped_blank_pages": skipped,
            "message": "No more pages. Archive any remaining buffer, then finish.",
            **self._buffer_snapshot(),
        }

    def _decision_for_page(self, kind: str, phase: str, required: str | None, buffer_full: bool) -> str:
        """Tell the model how to split front matter vs chapter pages."""
        if phase in {"credits", "contents", "preface"} and required:
            if kind in {"contents", "preface", "chapter", "introduction"} and phase != kind:
                if kind == "contents" and phase == "credits":
                    return (
                        'This page looks like CONTENTS. Archive the ready buffer to '
                        '"Credits.md" with archive_unrelated (path+title only), then keep '
                        "this Contents page as the new buffer and archive it to Contents.md."
                    )
                if kind == "preface" and phase in {"credits", "contents"}:
                    return (
                        f'Preface detected but front-matter phase is "{phase}". '
                        f'First archive to "{required}", then continue to Preface.md.'
                    )
                if kind in {"chapter", "introduction"} and phase != "chapters":
                    return (
                        f'Chapter/body text appeared during "{phase}". '
                        f'Archive current buffer to "{required}" now. Do NOT keep dumping '
                        "later chapters into Credits.md."
                    )
            if not self.buffer:
                return (
                    f'Front-matter phase "{phase}": keep_related to start the buffer, then '
                    f'archive to "{required}" as soon as this section ends.'
                )
            if buffer_full:
                return (
                    f'Buffer full during "{phase}". archive_unrelated/archive_buffer to '
                    f'"{required}" only.'
                )
            return (
                f'Front-matter phase "{phase}". Keep only pages for this section, then '
                f'archive_buffer to "{required}". Never reuse an already-written front-matter file.'
            )
        if buffer_full:
            return (
                "Ready buffer is FULL. Archive to a chapter path under a registered folder "
                '(e.g. "Step-by-Step_Characters/Overview.md") with path+title only.'
            )
        if not self.buffer:
            return "First page with text: call keep_related to start the ready buffer."
        return (
            "Compare this page to comparison_context. keep_related if same section; "
            "archive_unrelated/archive_partial when the chapter/topic changes. "
            "One Markdown file per section — never append new chapters onto Credits.md."
        )

    def keep_related(self, reason: str | None = None):
        current = self._require_current()
        if len(self.buffer) >= MAX_BUFFER_PAGES:
            raise ValueError(
                f"Ready buffer already has {MAX_BUFFER_PAGES} pages and must be archived "
                "before keeping more. Call archive_unrelated or archive_partial now "
                "so a .md file is written."
            )
        self.buffer.append(current)
        self.current = None
        full = len(self.buffer) >= MAX_BUFFER_PAGES
        return {
            "action": "keep_related",
            "appended_page": current["page"],
            "reason": (reason or "").strip() or None,
            "buffer_full": full,
            **self._buffer_snapshot(),
            "next": (
                "Buffer is full. On the next page, archive_unrelated or archive_partial "
                "to write a Markdown file before accumulating more."
                if full
                else "Call read_next_page for the following page. "
                "Archive as soon as the topic changes — do not wait for EOF."
            ),
        }

    def archive_unrelated(
        self,
        path: str,
        title: str,
        body: str | None = None,
        hub: str | None = None,
        reason: str | None = None,
    ):
        # Models often call archive_unrelated when they meant archive_buffer
        # (buffer ready, no pending current page).
        if self.current is None and self.buffer:
            result = self.archive_buffer(path=path, title=title, body=body, hub=hub)
            result["note"] = (
                "No current page was pending; archived the ready buffer "
                "(same as archive_buffer)."
            )
            result["reason"] = (reason or "").strip() or None
            return result
        current = self._require_current()
        if not self.buffer:
            # Nothing prior to archive: start buffer with the current page.
            self.buffer = [current]
            self.current = None
            return {
                "action": "archive_unrelated",
                "archived": None,
                "note": "Buffer was empty; started a new ready buffer with the current page.",
                "reason": (reason or "").strip() or None,
                **self._buffer_snapshot(),
                "next": "Call read_next_page.",
            }
        body_text = (body or "").strip() or self._buffer_text()
        written = self.write_page(path, title, body_text, hub=hub)
        self.buffer = [current]
        self.current = None
        return {
            "action": "archive_unrelated",
            "archived": written,
            "used_buffer_text": not bool((body or "").strip()),
            "reason": (reason or "").strip() or None,
            **self._buffer_snapshot(),
            "next": "Call read_next_page.",
        }

    def archive_partial(
        self,
        path: str,
        title: str,
        related_body: str | None = None,
        remainder: str | None = None,
        hub: str | None = None,
        reason: str | None = None,
    ):
        current = self._require_current()
        related_text = (related_body or "").strip() or self._buffer_text()
        remainder_text = (remainder or "").strip() or (current.get("text") or "").strip()
        if not related_text:
            raise ValueError(
                "related_body is empty and the ready buffer is empty. "
                "Provide related_body or keep_related some pages first."
            )
        if not remainder_text:
            raise ValueError(
                "remainder is required after a split. Keep the post-split text of this "
                "page ready so it can be compared with the next page."
            )
        written = self.write_page(path, title, related_text, hub=hub)
        # Keep the leftover half of the split page as the ready comparison context.
        self.buffer = [
            {
                "page": current["page"],
                "text": remainder_text,
                "split_remainder": True,
            }
        ]
        self.current = None
        return {
            "action": "archive_partial",
            "archived": written,
            "reason": (reason or "").strip() or None,
            "kept_split_remainder": True,
            "split_page": current["page"],
            **self._buffer_snapshot(),
            "next": (
                "Remainder of the split page is ready as comparison context. "
                "Call read_next_page and judge relatedness against that remainder."
            ),
        }

    def archive_buffer(
        self, path: str, title: str, body: str | None = None, hub: str | None = None
    ):
        if self.current is not None:
            raise ValueError(
                "Current page is still pending. Decide with keep_related / "
                "archive_unrelated / archive_partial before archive_buffer."
            )
        if not self.buffer:
            return {
                "action": "archive_buffer",
                "archived": None,
                "note": "Buffer already empty.",
                **self._buffer_snapshot(),
            }
        body_text = (body or "").strip() or self._buffer_text()
        written = self.write_page(path, title, body_text, hub=hub)
        self.buffer = []
        return {
            "action": "archive_buffer",
            "archived": written,
            "used_buffer_text": not bool((body or "").strip()),
            **self._buffer_snapshot(),
        }

    def list_output_files(self):
        files = sorted(
            path.relative_to(self.out_dir).as_posix()
            for path in self.out_dir.rglob("*.md")
            if path.is_file()
        )
        return {"files": files}

    def read_output_file(self, path: str):
        target = _safe_rel(self.out_dir, path)
        if not target.is_file():
            raise FileNotFoundError(f"Missing output file: {path}")
        return {
            "path": target.relative_to(self.out_dir).as_posix(),
            "content": target.read_text(encoding="utf-8"),
        }

    def write_page(self, path: str, title: str, body: str, hub: str | None = None):
        relative = self._validate_write_path(path)
        target = _safe_rel(self.out_dir, relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        # If path was coerced (Credits.md → Contents.md), title should match the file.
        stem = Path(relative).stem
        if Path(relative).name.casefold() in ROOT_STANDALONE:
            title = stem.replace("_", " ")
        parts = [f"# {title.strip()}", ""]
        hub_name = (hub or "").strip()
        # Credits / Preface / Contents stay unconnected — never inject hub links.
        if Path(relative).name.casefold() in ROOT_STANDALONE:
            hub_name = ""
        body_text = (body or "").strip()
        if hub_name and not _has_wikilink(body_text, hub_name):
            parts.append(f"See also [[{hub_name}]].")
            parts.append("")
        parts.append(body_text)
        parts.append("")
        content = "\n".join(parts)
        target.write_text(content, encoding="utf-8")
        rel = target.relative_to(self.out_dir).as_posix()
        if rel not in self.written:
            self.written.append(rel)
        result = {
            "written": rel,
            "bytes": len(content.encode("utf-8")),
            "connected": bool(hub_name),
        }
        result.update(self._after_write(rel))
        return result

    def write_hub(self, name: str, description: str, members: list):
        hub = name.strip()
        if not hub:
            raise ValueError("Hub name is required.")
        # Hubs must live under a Contents folder, e.g. Races/Race.md — not at root.
        if "/" not in hub.replace("\\", "/"):
            raise ValueError(
                "Hub path must be under a Contents folder, e.g. Races/Race or Classes/Class."
            )
        relative = self._validate_write_path(hub if hub.casefold().endswith(".md") else hub + ".md")
        target = _safe_rel(self.out_dir, relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        hub_title = Path(relative).stem
        member_names = [str(item).strip() for item in (members or []) if str(item).strip()]
        lines = [
            f"# {hub_title}",
            "",
            (description or "").strip(),
            "",
            "## Members",
            "",
        ]
        for member in member_names:
            lines.append(f"- [[{member}]]")
        lines.append("")
        content = "\n".join(lines)
        target.write_text(content, encoding="utf-8")
        rel = target.relative_to(self.out_dir).as_posix()
        if rel not in self.written:
            self.written.append(rel)
        return {"written": rel, "members": member_names}

    def add_wikilink(self, path: str, target: str, section: str | None = None):
        file_path = _safe_rel(self.out_dir, path)
        if not file_path.is_file():
            raise FileNotFoundError(f"Missing output file: {path}")
        text = file_path.read_text(encoding="utf-8")
        link_target = target.strip()
        if _has_wikilink(text, link_target):
            return {
                "path": file_path.relative_to(self.out_dir).as_posix(),
                "target": link_target,
                "changed": False,
            }
        link_line = f"- [[{link_target}]]"
        heading = (section or "").strip()
        if heading:
            marker = f"## {heading}"
            if marker in text:
                text = text.replace(marker, marker + "\n" + link_line, 1)
            else:
                text = text.rstrip() + f"\n\n{marker}\n\n{link_line}\n"
        else:
            lines = text.splitlines()
            if lines and lines[0].startswith("#"):
                insert_at = 1
                while insert_at < len(lines) and not lines[insert_at].strip():
                    insert_at += 1
                lines[insert_at:insert_at] = ["", f"See also [[{link_target}]].", ""]
                text = "\n".join(lines).rstrip() + "\n"
            else:
                text = f"See also [[{link_target}]].\n\n" + text
        file_path.write_text(text, encoding="utf-8")
        rel = file_path.relative_to(self.out_dir).as_posix()
        if rel not in self.written:
            self.written.append(rel)
        return {
            "path": rel,
            "target": link_target,
            "changed": True,
        }

    def finish(self, summary: str):
        if self.current is not None:
            raise ValueError(
                "Current page still pending a relatedness decision before finish."
            )
        if self.buffer:
            raise ValueError(
                "Ready buffer is not empty. Call archive_buffer first, then finish."
            )
        self.finished = True
        self.finish_summary = (summary or "").strip()
        return {
            "status": "finished",
            "summary": self.finish_summary,
            "files": list(self.written),
        }


def format_tool_result(result) -> str:
    """Serialize a tool result for the chat transcript (truncated for local models)."""
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if len(text) <= MAX_TOOL_RESULT_CHARS:
        return text
    return (
        text[: MAX_TOOL_RESULT_CHARS - 80]
        + "\n… [truncated: result too large; continue page-by-page]"
    )
