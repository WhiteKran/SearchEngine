"""Tool schemas and implementations for the PDF extraction agent."""

from __future__ import annotations

import json
import re
from pathlib import Path

from pdf_extractor import pdf_io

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
                        "description": "Text to archive (buffer + related part of current page).",
                    },
                    "remainder": {
                        "type": "string",
                        "description": (
                            "Unrelated remainder of the split page. Kept ready and used "
                            "to judge relatedness of the next page."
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
                "required": ["path", "title", "related_body", "remainder"],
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


def _safe_rel(out_dir: Path, relative: str) -> Path:
    """Resolve a relative vault path and reject escapes outside out_dir."""
    relative = relative.replace("\\", "/").lstrip("/")
    if not relative.endswith(".md"):
        relative = relative + ".md"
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

    def available_tools(self):
        return [schema["function"]["name"] for schema in TOOL_SCHEMAS]

    def dispatch(self, name: str, arguments: dict):
        handlers = {
            "viewer_status": self.viewer_status,
            "read_next_page": self.read_next_page,
            "keep_related": self.keep_related,
            "archive_unrelated": self.archive_unrelated,
            "archive_partial": self.archive_partial,
            "archive_buffer": self.archive_buffer,
            "register_contents": self.register_contents,
            "list_output_files": self.list_output_files,
            "read_output_file": self.read_output_file,
            "write_hub": self.write_hub,
            "add_wikilink": self.add_wikilink,
            "finish": self.finish,
        }
        if name not in handlers:
            raise ValueError(f"Unknown tool: {name}")
        return handlers[name](**arguments)

    def _normalize_folder(self, name: str) -> str:
        cleaned = (name or "").strip().replace("\\", "/").strip("/")
        cleaned = cleaned.replace(" ", "_")
        return cleaned

    def _validate_write_path(self, relative: str) -> str:
        """Allow root standalone pages, or paths under Contents-registered folders."""
        relative = relative.replace("\\", "/").lstrip("/")
        if not relative.endswith(".md"):
            relative = relative + ".md"
        parts = Path(relative).parts
        if len(parts) == 1:
            name = parts[0].casefold()
            if name in ROOT_STANDALONE or self.contents_registered:
                return relative
            # Before TOC is registered, only standalone front-matter is allowed at root.
            raise ValueError(
                f"Root page {relative!r} is not allowed. "
                "Use Credits.md, Preface.md, Contents.md, or Cover.md until "
                "register_contents has been called."
            )
        folder = self._normalize_folder(parts[0])
        if not self.contents_registered:
            raise ValueError(
                "Cannot create folders until Contents is archived and "
                "register_contents(...) has been called with TOC folder names."
            )
        allowed = {self._normalize_folder(item) for item in self.allowed_folders}
        allowed_cf = {item.casefold(): item for item in allowed}
        if folder.casefold() not in allowed_cf:
            raise ValueError(
                f"Folder {parts[0]!r} is not in the Contents map. "
                f"Allowed folders: {sorted(allowed) or '(none)'}."
            )
        # Rewrite with normalized folder spelling from the map when possible.
        canon = allowed_cf[folder.casefold()]
        rest = "/".join(parts[1:])
        return f"{canon}/{rest}"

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
            **self._buffer_snapshot(),
            "files_written": list(self.written),
        }

    def register_contents(self, folders: list, notes: str | None = None):
        names = []
        for item in folders or []:
            normalized = self._normalize_folder(str(item))
            if normalized and normalized.casefold() + ".md" not in ROOT_STANDALONE:
                names.append(normalized)
        if not names:
            raise ValueError(
                "register_contents requires at least one folder name from the Contents page."
            )
        self.allowed_folders = set(names)
        self.contents_registered = True
        return {
            "contents_registered": True,
            "allowed_folders": sorted(self.allowed_folders),
            "notes": (notes or "").strip() or None,
            "next": (
                "Create pages only under these folders. "
                "Credits.md and Preface.md stay at vault root with no hub links."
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
                self.current = {"page": page, "text": text}
                buffer_full = len(self.buffer) >= MAX_BUFFER_PAGES
                decision = (
                    "First page with text: call keep_related to start the ready buffer."
                    if not self.buffer
                    else (
                        "Ready buffer is FULL. Do NOT keep_related. "
                        "Call archive_unrelated or archive_partial now to write a .md file."
                        if buffer_full
                        else (
                            "Compare this page to the ready comparison_context"
                            + (
                                " (includes leftover text from a previous mid-page split)."
                                if any(row.get("split_remainder") for row in self.buffer)
                                else "."
                            )
                            + " Then call keep_related, archive_partial, or archive_unrelated."
                        )
                    )
                )
                return {
                    "eof": False,
                    "page": page,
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
        related_body: str,
        remainder: str,
        hub: str | None = None,
        reason: str | None = None,
    ):
        current = self._require_current()
        remainder_text = (remainder or "").strip()
        if not remainder_text:
            raise ValueError(
                "remainder is required after a split. Keep the post-split text of this "
                "page ready so it can be compared with the next page."
            )
        written = self.write_page(path, title, related_body, hub=hub)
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
        return {
            "written": rel,
            "bytes": len(content.encode("utf-8")),
            "connected": bool(hub_name),
        }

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
