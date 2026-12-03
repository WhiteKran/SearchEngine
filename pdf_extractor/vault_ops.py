"""Vault cleanup, checkpointing, Contents parsing, and OCR quality helpers."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

CHECKPOINT_NAME = "_checkpoint.json"
TRACE_NAME = "_extraction.json"

_TITLE_SPLIT = re.compile(r"[:.\-–—]\s+")
_TRAILING_PAGE = re.compile(r"(?:\.{2,}|\s+)\s*(\d{1,4})\s*$")
_CHAPTER_HEAD = re.compile(
    r"(?i)^(chapter\s+\d+|part\s+\d+|appendix\s+[a-z]|introduction)\b"
)


def looks_garbled(text: str) -> bool:
    """Heuristic: OCR/cover pages with little real language look garbled."""
    compact = " ".join((text or "").split())
    if len(compact) < 24:
        return True
    letters = sum(ch.isalpha() for ch in compact)
    if letters / max(len(compact), 1) < 0.45:
        return True
    # Many tiny punctuation/backslash tokens (common on artistic covers).
    weird = sum(compact.count(ch) for ch in r"\|/{}[]<>^~`")
    if weird >= 8 and letters < 80:
        return True
    tokens = re.findall(r"[A-Za-z]{3,}", compact)
    if len(tokens) < 4 and len(compact) > 40:
        return True
    return False


def choose_better_text(primary: str, fallback: str) -> tuple[str, str]:
    """Return (text, source_label) picking the less-garbled page text."""
    primary = (primary or "").strip()
    fallback = (fallback or "").strip()
    primary_bad = looks_garbled(primary)
    fallback_bad = looks_garbled(fallback)
    if primary and not primary_bad:
        return primary, "primary"
    if fallback and not fallback_bad:
        return fallback, "fallback"
    if len(fallback) > len(primary):
        return fallback, "fallback"
    return primary, "primary"


def _trailing_page(line: str) -> int | None:
    """Pull a trailing Contents page number if present."""
    match = _TRAILING_PAGE.search(line or "")
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def _line_without_page(line: str) -> str:
    return _TRAILING_PAGE.sub("", line or "").strip(" .")


def parse_contents_plan(text: str) -> list[dict]:
    """Extract TOC chapters as [{folder, start_page, label}, ...] for guided archiving."""
    plan = []
    seen = set()
    for raw_line in (text or "").splitlines():
        line = " ".join(raw_line.split()).strip(" .")
        if not line:
            continue
        lower = line.casefold()
        if lower.startswith(("preface", "contents", "credits", "index", "character sheet")):
            continue
        start_page = _trailing_page(line)
        title_line = _line_without_page(line)
        folder = None
        label = title_line
        if lower.startswith("introduction"):
            folder = "Introduction"
            label = "Introduction"
        elif re.match(r"(?i)^chapter\s+\d+", title_line):
            rest = _TITLE_SPLIT.split(re.sub(r"(?i)^chapter\s+\d+\s*", "", title_line), maxsplit=1)
            title = (rest[-1] if rest else title_line).strip(" .")
            folder = _slug_folder(title) or _slug_folder(title_line)
            label = title or title_line
        elif re.match(r"(?i)^part\s+\d+", title_line):
            rest = _TITLE_SPLIT.split(re.sub(r"(?i)^part\s+\d+\s*", "", title_line), maxsplit=1)
            title = (rest[-1] if rest else title_line).strip(" .")
            folder = _slug_folder(title) if title else None
            if not folder:
                folder = _slug_folder(title_line)
            label = title or title_line
        elif re.match(r"(?i)^appendix\s+[a-z]", title_line):
            rest = _TITLE_SPLIT.split(re.sub(r"(?i)^appendix\s+[a-z]\s*", "", title_line), maxsplit=1)
            title = (rest[-1] if rest else title_line).strip(" .")
            folder = _slug_folder(title) or _slug_folder(title_line)
            label = title or title_line
        elif _CHAPTER_HEAD.match(title_line):
            folder = _slug_folder(title_line)
        if folder and folder.casefold() not in seen:
            seen.add(folder.casefold())
            entry = {"folder": folder, "label": label}
            if start_page is not None:
                entry["start_page"] = start_page
            plan.append(entry)
    # Fill missing end_page from the next chapter's start when available.
    for index, entry in enumerate(plan):
        if "start_page" not in entry:
            continue
        for later in plan[index + 1 :]:
            if "start_page" in later:
                entry["end_page"] = max(entry["start_page"], later["start_page"] - 1)
                break
    return plan


def parse_contents_folders(text: str) -> list[str]:
    """Extract likely top-level folder names from a Contents page."""
    return [entry["folder"] for entry in parse_contents_plan(text)]


def _slug_folder(name: str) -> str:
    cleaned = re.sub(r"[^\w\s\-]+", "", name or "", flags=re.UNICODE)
    cleaned = cleaned.strip().replace(" ", "_")
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    if not cleaned or cleaned.casefold() in {"preface", "contents", "credits", "cover"}:
        return ""
    return cleaned


def clean_vault(out_dir: Path) -> dict:
    """Remove prior Markdown notes and checkpoint from an extraction vault."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    removed = []
    for path in sorted(out_dir.rglob("*"), reverse=True):
        if path.is_file() and path.name not in {TRACE_NAME}:
            if path.suffix.casefold() == ".md" or path.name == CHECKPOINT_NAME:
                path.unlink(missing_ok=True)
                removed.append(path.relative_to(out_dir).as_posix())
        elif path.is_dir() and path != out_dir:
            try:
                path.rmdir()
            except OSError:
                pass
    return {"removed": removed, "out_dir": str(out_dir.resolve())}


def checkpoint_path(out_dir: Path) -> Path:
    return Path(out_dir) / CHECKPOINT_NAME


def save_checkpoint(out_dir: Path, state: dict) -> Path:
    """Write resumable extractor state beside the vault."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = checkpoint_path(out_dir)
    path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    return path


def load_checkpoint(out_dir: Path) -> dict | None:
    """Load checkpoint JSON if present."""
    path = checkpoint_path(out_dir)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def front_matter_phase(written: list[str]) -> str:
    """Return the next expected front-matter step from files already written."""
    names = {Path(item).name.casefold() for item in written}
    if "credits.md" not in names:
        return "credits"
    if "contents.md" not in names:
        return "contents"
    if "preface.md" not in names:
        return "preface"
    return "chapters"


def detect_page_kind(text: str) -> str:
    """Classify a PDF page for front-matter / chapter routing hints."""
    raw = text or ""
    compact = " ".join(raw.split())
    head = compact[:120].casefold()
    first_lines = "\n".join(raw.splitlines()[:8]).casefold()
    if first_lines.lstrip().startswith("contents") or head.startswith("contents"):
        return "contents"
    if re.search(r"(?im)^\s*credits\b", raw) or head.startswith("credits"):
        return "credits"
    if re.search(r"(?im)^\s*preface\b", raw) or head.startswith("preface"):
        return "preface"
    if re.search(r"(?im)^\s*introduction\b", raw):
        return "introduction"
    if re.search(r"(?im)^\s*chapter\s+\d+", raw):
        return "chapter"
    if looks_garbled(raw) or len(compact) < 80:
        return "cover"
    return "body"


def required_front_matter_path(phase: str) -> str | None:
    """Vault-relative path required for the current front-matter phase."""
    return {
        "credits": "Credits.md",
        "contents": "Contents.md",
        "preface": "Preface.md",
    }.get(phase)
