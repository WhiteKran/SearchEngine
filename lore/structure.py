"""Folder/filename structure helpers — vault paths carry lore too."""

from __future__ import annotations

import re
from pathlib import Path

from lore.terms import terms

# Plural/category nouns used to decide when a subfolder is a group, not an entity.
CATEGORY_GROUPS = (
    frozenset({"plane", "planes"}),
    frozenset({"planet", "planets"}),
    frozenset({"god", "gods", "goddess", "goddesses"}),
    frozenset({"city", "cities", "citie", "town", "towns"}),
    frozenset({"race", "races"}),
    frozenset({"rule", "rules"}),
    frozenset({"pc", "pcs"}),
    frozenset({"npc", "npcs"}),
    frozenset({"disease", "diseases"}),
)


def normalize_question(question: str) -> str:
    """Fix common glued typos before planning (Howm any -> how many)."""
    text = question
    text = re.sub(r"\bhowm\s+any\b", "how many", text, flags=re.I)
    text = re.sub(r"\bhown\s+any\b", "how many", text, flags=re.I)
    text = re.sub(r"\bhowmany\b", "how many", text, flags=re.I)
    # Capacity idioms, not calendar/Time-folder cues.
    text = re.sub(r"\bat the same time\b", " ", text, flags=re.I)
    text = re.sub(r"\bat once\b", " ", text, flags=re.I)
    text = re.sub(r"\bsimultaneously\b", " ", text, flags=re.I)
    text = re.sub(r"\b(\d+)(?:st|nd|rd|th)\b", r"\1", text, flags=re.I)
    return text


def structural_lines(relative_path: str) -> list[tuple[int, str]]:
    """Searchable lines derived from filename and folder segments.

    line -1 = filename stem
    line <= -100 = folder segment (citation shows as folder)
    """
    path = Path(relative_path)
    rows: list[tuple[int, str]] = [(-1, path.stem)]
    for index, part in enumerate(path.parts[:-1]):
        if part in {".", ""}:
            continue
        rows.append((-100 - index, part))
    return rows


def cite_location(file_path: str, line) -> str:
    """Human-readable citation for body lines, filenames, or folders."""
    if line == -1:
        return f"{file_path} (filename)"
    if isinstance(line, int) and line <= -100:
        parts = Path(file_path).parts
        idx = -100 - line
        label = parts[idx] if 0 <= idx < len(parts) - 1 else "folder"
        return f"{file_path} (folder: {label})"
    return f"{file_path}, line {line}"


def all_folder_paths(docs: dict) -> set[str]:
    """Every vault-relative folder that contains at least one note."""
    folders: set[str] = set()
    for name in docs:
        parts = Path(name).parts[:-1]
        for end in range(1, len(parts) + 1):
            folders.add("/".join(parts[:end]))
    return folders


def folder_leaf_words(folder: str) -> list[str]:
    """Content words from the folder's leaf name."""
    leaf = folder.rsplit("/", 1)[-1]
    return [word for word in re.findall(r"[a-z0-9]+", leaf.lower()) if len(word) > 1]


def folder_leaf_match(folder: str, tokens: set[str]) -> tuple[bool, int]:
    """Whether every leaf word matches the query; hit_count = matched words."""
    words = folder_leaf_words(folder)
    if not words:
        return False, 0
    matched = 0
    for word in words:
        if terms(word) & tokens:
            matched += 1
    return matched == len(words), matched


def query_categories(tokens: set[str]) -> set[str]:
    """Category token sets implied by the query (planes, planets, gods, ...)."""
    found: set[str] = set()
    for group in CATEGORY_GROUPS:
        if tokens & group:
            found |= group
    return found


def path_query_hits(folder: str, tokens: set[str]) -> int:
    """How many path segments match the query."""
    hit = 0
    for part in folder.split("/"):
        if any(terms(word) & tokens for word in folder_leaf_words(part)):
            hit += 1
    return hit


# Listing verbs/nouns — not the thing being listed ("names of the PCs").
LIST_META_TOKENS = frozenset({"name", "names", "list", "lists"})


def catalog_match_tokens(tokens: set[str]) -> set[str]:
    """Tokens used to pick catalog folders.

    Drops name/list meta-words when a real subject remains, so
    'names of the PCs' matches PCs/ and not Towns/Names/.
    """
    focused = set(tokens) - LIST_META_TOKENS
    return focused if focused else set(tokens)


def matching_catalog_roots(docs: dict, tokens: set[str]) -> list[str]:
    """Most specific folders whose names are covered by the query tokens.

    Prefers richer path matches (Gods/Alive over Towns/Names) and deeper
    folders when leaf specificity is equal (Rocky Planets over Planets).
    """
    match_tokens = catalog_match_tokens(tokens)
    scored: list[tuple[int, int, int, str]] = []
    for folder in all_folder_paths(docs):
        ok, hits = folder_leaf_match(folder, match_tokens)
        if not ok or hits == 0:
            continue
        depth = folder.count("/") + 1
        scored.append((hits, path_query_hits(folder, match_tokens), depth, folder))
    if not scored:
        return []
    best_hits = max(item[0] for item in scored)
    strong = [item for item in scored if item[0] == best_hits]
    best_path = max(item[1] for item in strong)
    stronger = [item for item in strong if item[1] == best_path]
    best_depth = max(item[2] for item in stronger)
    pool = [folder for _, __, depth, folder in stronger if depth == best_depth]
    return sorted(
        folder
        for folder in pool
        if not any(other != folder and other.startswith(folder + "/") for other in pool)
    )


def _is_directory_child(docs: dict, parent: str, child: str) -> bool:
    prefix = f"{parent}/{child}/"
    return any(name.startswith(prefix) for name in docs)


def _should_expand_group(child: str, category: set[str], parent: str = "") -> bool:
    """True when child folder is a grouping of the counted category.

    Inner Planes / Outer Planes / Lower Planes expand for a planes query.
    Nested same-category folders expand too (My Pcs under PCs).
    The Nine Hells does not (no shared category term) — counted as one plane.
    """
    child_terms = set()
    for word in folder_leaf_words(child):
        child_terms |= terms(word)
    if category and child_terms & category:
        return True
    if parent:
        parent_terms = set()
        for word in folder_leaf_words(parent.rsplit("/", 1)[-1]):
            parent_terms |= terms(word)
        if child_terms & parent_terms:
            return True
    return False


def _normalize_label(name: str) -> str:
    text = name.casefold().strip()
    if text.startswith("the "):
        text = text[4:]
    return text


def _hub_note(docs: dict, parent: str, child: str) -> str | None:
    """Representative note for a named entity folder (Astea.md, Nine Hells.md)."""
    prefix = f"{parent}/{child}/"
    exact = f"{prefix}{child}.md"
    if exact in docs:
        return exact
    parent_depth = len(Path(parent).parts)
    child_norm = _normalize_label(child)
    for name in docs:
        if not name.startswith(prefix):
            continue
        parts = Path(name).parts
        if len(parts) != parent_depth + 2:
            continue
        if _normalize_label(Path(name).stem) == child_norm:
            return name
    return None


def _is_overview_note(child: str, parent: str) -> bool:
    """True for index/hub notes that restate the folder, not a listed entity.

    Examples under Diseases/: Diseases.md, Diseases of Falyimoar.md
    Does not match entity titles like Potion of Reverse Gender under Potions/
    (stem must lead with the folder's category phrase, then 'of').
    """
    leaf = parent.rsplit("/", 1)[-1]
    child_cf = child.casefold().strip()
    leaf_cf = leaf.casefold().strip()
    if child_cf == leaf_cf:
        return True
    if child_cf.startswith(leaf_cf + " of "):
        return True
    child_words = re.findall(r"[a-z0-9]+", child_cf)
    leaf_words = re.findall(r"[a-z0-9]+", leaf_cf)
    if len(child_words) >= 2 and child_words[1] == "of" and leaf_words:
        # Disease of X under Diseases/ via light singular/plural morph.
        if terms(child_words[0]) & terms(leaf_words[-1]):
            if len(leaf_words) == 1 or terms(child_words[0]) & terms(leaf_words[0]):
                return True
    return False


def _direct_children(docs: dict, parent: str) -> dict[str, str]:
    """Direct child label -> representative note path (file or nested path)."""
    parent_parts = tuple(parent.split("/"))
    depth = len(parent_parts)
    children: dict[str, str] = {}
    for name in docs:
        parts = Path(name).parts
        if parts[:depth] != parent_parts:
            continue
        if len(parts) == depth + 1:
            stem = Path(name).stem
            if _is_overview_note(stem, parent):
                continue
            children.setdefault(stem, name)
        elif len(parts) > depth + 1:
            child = parts[depth]
            hub = _hub_note(docs, parent, child)
            children.setdefault(child, hub or name)
    return children


def enumerate_entities(
    docs: dict, parent: str, tokens: set[str]
) -> dict[str, str]:
    """Recursively list countable entities under parent.

    - Plain notes are entities.
    - Subfolders whose names include the query category (e.g. Inner Planes)
      are expanded.
    - Other subfolders are skipped for this category (e.g. Cities under planes).
    - Overview/hub notes (Diseases.md, Diseases of Falyimoar.md) are skipped.
    """
    category = query_categories(tokens)
    entities: dict[str, str] = {}
    for child, note in sorted(_direct_children(docs, parent).items()):
        child_path = f"{parent}/{child}"
        if _is_directory_child(docs, parent, child):
            if _should_expand_group(child, category, parent):
                # Inner Planes / My Pcs: dig deeper into same-category groups.
                entities.update(enumerate_entities(docs, child_path, tokens))
            else:
                hub = _hub_note(docs, parent, child)
                if hub:
                    # Named entity folder (e.g. Hospitable/Astea/Astea.md).
                    entities[child] = hub
                # Else organizational folder without a hub (e.g. Cities/) — skip.
            continue
        if _is_overview_note(child, parent):
            continue
        entities[child] = note
    return entities


def catalog_rows(docs: dict, tokens: set[str]) -> list[dict]:
    """List entities from the most specific matching vault folders."""
    roots = matching_catalog_roots(docs, tokens)
    if not roots:
        return []
    multi = len(roots) > 1
    rows: list[dict] = []
    for parent in roots:
        label = parent.rsplit("/", 1)[-1]
        for child, note in sorted(enumerate_entities(docs, parent, tokens).items()):
            path_terms = terms(child) | terms(label)
            for part in parent.split("/"):
                path_terms |= terms(part)
            passage = f"{child} ({label})" if multi else child
            rows.append(
                {
                    "file": note if note in docs else f"{parent}/{child}",
                    "line": -1 if note in docs else -100,
                    "passage": passage,
                    "overlap": len(tokens & path_terms),
                    "weight_bonus": 0.0,
                    "source_kind": "filename" if note in docs else "folder",
                    "catalog_root": parent,
                }
            )
    unique: dict[str, dict] = {}
    for row in rows:
        key = row["passage"].casefold()
        prior = unique.get(key)
        if prior is None or (
            prior.get("source_kind") == "folder" and row.get("source_kind") == "filename"
        ):
            unique[key] = row
    out = list(unique.values())
    out.sort(key=lambda row: (row["passage"].casefold(), row["file"]))
    return out
