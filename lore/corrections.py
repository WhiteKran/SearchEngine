"""Live correction helpers: write vault notes and rebuild the search graph."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from lore.explorer import Explorer


def normalize_vault_path(corpus: Path, raw: str) -> str:
    """Normalize any user path to a corpus-root-relative posix path (no leading /)."""
    corpus = corpus.resolve()
    cleaned = raw.strip().strip("\"'").replace("\\", "/")
    if not cleaned:
        raise ValueError("Note path is empty.")
    candidate = Path(cleaned)
    if candidate.is_absolute():
        resolved = candidate.resolve()
        if not resolved.is_relative_to(corpus):
            raise ValueError("Absolute path must be inside the corpus root.")
        cleaned = resolved.relative_to(corpus).as_posix()
    cleaned = cleaned.lstrip("/")
    # If the user prefixed the corpus folder name (sample/Rules/...), strip it.
    corpus_name = corpus.name
    if cleaned == corpus_name or cleaned.startswith(corpus_name + "/"):
        cleaned = cleaned[len(corpus_name) :].lstrip("/")
    if not cleaned:
        raise ValueError("Note path is empty.")
    if ".." in Path(cleaned).parts:
        raise ValueError("Note path cannot contain '..'.")
    if not cleaned.lower().endswith(".md"):
        cleaned += ".md"
    return cleaned


def resolve_note_path(corpus: Path, relative: str) -> Path:
    """Resolve a vault-root-relative note path and keep it inside the corpus."""
    corpus = corpus.resolve()
    cleaned = normalize_vault_path(corpus, relative)
    without_md = cleaned[:-3]
    folder = corpus / without_md
    # Typing just "Magic" when Magic/ is a folder — require a root-based file path.
    if folder.is_dir() and not (corpus / cleaned).is_file():
        raise ValueError(
            f"'{without_md}' is a folder at the vault root. "
            f"Use a full path from the root, e.g. '{without_md}/Some Note.md'."
        )
    path = (corpus / cleaned).resolve()
    if not path.is_relative_to(corpus):
        raise ValueError("Note path must stay inside the corpus root.")
    return path


def format_note(
    title: str,
    body: str,
    aliases: list[str] | None = None,
    wikilinks: list[str] | None = None,
) -> str:
    """Build Markdown for a new or replacement note."""
    lines: list[str] = []
    aliases = [item.strip() for item in (aliases or []) if item.strip()]
    if aliases:
        lines.append("---")
        lines.append("aliases:")
        for alias in aliases:
            lines.append(f"  - {alias}")
        lines.append("---")
        lines.append("")
    title = title.strip()
    if title:
        lines.append(f"# {title}")
        lines.append("")
    body = body.strip()
    if body:
        lines.append(body)
        lines.append("")
    links = [item.strip() for item in (wikilinks or []) if item.strip()]
    if links:
        lines.append("Related: " + " ".join(f"[[{link}]]" for link in links))
        lines.append("")
    return "\n".join(lines)


def append_correction(existing: str, body: str, wikilinks: list[str] | None = None) -> str:
    """Append a dated correction section to an existing note."""
    text = existing.rstrip() + "\n\n"
    text += f"## Correction ({date.today().isoformat()})\n\n"
    text += body.strip() + "\n"
    links = [item.strip() for item in (wikilinks or []) if item.strip()]
    if links:
        text += "\n" + " ".join(f"[[{link}]]" for link in links) + "\n"
    return text


def write_note(
    corpus: Path,
    relative: str,
    body: str,
    *,
    title: str = "",
    aliases: list[str] | None = None,
    wikilinks: list[str] | None = None,
    mode: str = "replace",
) -> Path:
    """Create or update a Markdown note under the corpus.

    mode:
      - replace: write a full note from title/body/aliases/wikilinks
      - append: append a dated correction section to an existing note
    """
    path = resolve_note_path(corpus, relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    if mode == "append":
        if not path.is_file():
            raise ValueError(f"Cannot append; note does not exist: {path.relative_to(corpus.resolve())}")
        current = path.read_text(encoding="utf-8-sig")
        path.write_text(append_correction(current, body, wikilinks), encoding="utf-8")
    else:
        stem_title = title or Path(path).stem
        path.write_text(
            format_note(stem_title, body, aliases=aliases, wikilinks=wikilinks),
            encoding="utf-8",
        )
    return path


def list_vault(corpus: Path, relative: str = "") -> dict:
    """List folders and Markdown notes under a vault-root path."""
    corpus = corpus.resolve()
    cleaned = relative.strip().strip("\"'").replace("\\", "/").lstrip("/")
    if cleaned.lower().endswith(".md"):
        cleaned = cleaned[:-3]
    if ".." in Path(cleaned).parts:
        raise ValueError("Path cannot contain '..'.")
    corpus_name = corpus.name
    if cleaned == corpus_name or cleaned.startswith(corpus_name + "/"):
        cleaned = cleaned[len(corpus_name) :].lstrip("/")
    target = corpus if not cleaned else (corpus / cleaned).resolve()
    if not target.is_relative_to(corpus):
        raise ValueError("Path must stay inside the corpus root.")
    if not target.exists():
        raise ValueError(f"Not found from vault root: {cleaned or '.'}")
    if target.is_file():
        rel = target.relative_to(corpus).as_posix()
        return {"path": rel, "folders": [], "notes": [Path(rel).name]}
    if not target.is_dir():
        raise ValueError(f"Not a folder: {cleaned}")
    folders: list[str] = []
    notes: list[str] = []
    for child in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if child.name.startswith("."):
            continue
        if child.is_dir():
            folders.append(child.name + "/")
        elif child.suffix.lower() == ".md":
            notes.append(child.name)
    display = cleaned if cleaned else "."
    return {"path": display, "folders": folders, "notes": notes}


def rebuild_graph(corpus: Path, map_path: Path) -> dict:
    """Rescan the vault and rewrite the JSON search map (fresh visit counts)."""
    explorer = Explorer(corpus, map_path, rebuild=True)
    explorer.save()
    return {
        "documents": len(explorer.docs),
        "hyperlinks": len(explorer.hyperlinks),
        "map_path": str(map_path),
    }
