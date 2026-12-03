"""Explorer: read the Markdown corpus and maintain the search map."""

from collections import defaultdict
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from lore.structure import catalog_rows, structural_lines
from lore.terms import concept_overlap, concepts, terms

LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
WIKI = re.compile(r"!?\[\[([^\]\n]+)\]\]")


def searchable_line(line: str) -> str:
    """Keep prose for search; replace [label](url) with label so Roll20 links stay indexed."""
    return LINK.sub(r"\1", line).strip()


def table_row_number(passage: str) -> int | None:
    """Parse leading markdown-table index like '| 87 | ...'."""
    match = re.match(r"^\|\s*(\d+)\s*\|", passage.strip())
    return int(match.group(1)) if match else None


def query_numbers(tokens) -> set[int]:
    return {int(token) for token in tokens if token.isdigit()}


def parse_aliases(raw: str) -> list[str]:
    """Read Obsidian-style YAML aliases from a note's front matter."""
    if not raw.startswith("---"):
        return []
    end = raw.find("\n---", 3)
    if end < 0:
        return []
    aliases: list[str] = []
    in_aliases = False
    for line in raw[3:end].splitlines():
        stripped = line.strip()
        if stripped == "aliases:" or stripped.startswith("aliases:"):
            in_aliases = True
            inline = stripped.partition(":")[2].strip()
            if inline.startswith("[") and inline.endswith("]"):
                for part in inline[1:-1].split(","):
                    label = part.strip().strip("'\"")
                    if label:
                        aliases.append(label)
                in_aliases = False
            continue
        if not in_aliases:
            continue
        if stripped.startswith("- "):
            aliases.append(stripped[2:].strip().strip("'\""))
            continue
        if stripped and not line[:1].isspace():
            break
    return aliases


class Explorer:
    """Indexes local Markdown notes and performs lexical file searches.

    The explorer is the environment interface. It loads notes, builds a
    hyperlink/wikilink graph, ranks passages by query-term overlap, updates
    visit counts, and writes the JSON search map. It never decides when to stop;
    that is the planner's job.
    """

    def __init__(self, root, map_path, rebuild):
        """Index the corpus and restore visit history from the map when allowed.

        Purpose:
            Prepare docs, folders, edges, and wikilink targets for search.
        """
        self.root = root.resolve()
        self.map_path = map_path
        # load previous map unless rebuild
        previous = (
            json.loads(map_path.read_text(encoding="utf-8"))
            if map_path.exists() and not rebuild
            else {}
        )
        # reject map if it belongs to a different corpus root
        if previous and previous.get("corpus") != str(self.root):
            raise ValueError("Map belongs to a different corpus. Use a different map or --rebuild.")
        self.docs = {}
        self.folders = {}
        # for each *.md under root:
        #     store folder, links, wiki links, searchable lines, visits
        for path in sorted(self.root.rglob("*.md")):
            if not path.is_file() or not path.resolve().is_relative_to(self.root):
                continue
            name = path.relative_to(self.root).as_posix()
            folder = Path(name).parent.as_posix()
            raw = path.read_text(encoding="utf-8-sig")
            body_lines = []
            for i, line in enumerate(raw.splitlines(), 1):
                if not line.strip():
                    continue
                # Keep markdown headings as prose ("# Panic Attack Table" -> title).
                raw_line = re.sub(r"^#{1,6}\s*", "", line).strip()
                if not raw_line:
                    continue
                text = searchable_line(raw_line)
                if text:
                    body_lines.append((i, text))
            # Folder names and filenames are lore too, not only body text.
            self.docs[name] = {
                "folder": folder,
                "links": LINK.findall(raw),
                "wiki": WIKI.findall(raw),
                "aliases": parse_aliases(raw),
                "lines": structural_lines(name) + body_lines,
                "visits": previous.get("documents", {}).get(name, {}).get("visits", 0),
            }
            self.folders[folder] = previous.get("folders", {}).get(folder, 0)
        self.edges = {name: set() for name in self.docs}
        self.hyperlinks = []

        # keep wiki_targets for planner follow-wikilink decisions
        self.wiki_targets = {name: set() for name in self.docs}
        by_stem = defaultdict(list)
        by_path = defaultdict(list)
        for name in self.docs:
            by_stem[Path(name).stem.casefold()].append(name)
            by_path[name.casefold()].append(name)

        # build undirected edges from wikilinks
        for name, doc in self.docs.items():
            for link in doc["wiki"]:
                href, _, alias = link.partition("|")
                reference = href.split("#", 1)[0].strip().replace("\\", "/")
                if not reference:
                    matches = [name]
                elif "/" in reference:
                    filename = reference if reference.casefold().endswith(".md") else reference + ".md"
                    matches = by_path[filename.lstrip("/").casefold()]
                else:
                    filename = reference[:-3] if reference.casefold().endswith(".md") else reference
                    matches = by_stem[filename.casefold()]
                target = matches[0] if len(matches) == 1 else None
                self.hyperlinks.append(
                    {
                        "source": name,
                        "label": alias or href,
                        "href": href,
                        "kind": "wikilink",
                        "indexed_target": target,
                    }
                )
                if target is not None and target != name:
                    self.wiki_targets[name].add(target)
                    self.edges[name].add(target)
                    self.edges[target].add(name)
                    
        # build undirected edges from markdown links
        for name, doc in self.docs.items():
            for label, href in doc["links"]:
                try:
                    url = urlsplit(href)
                    if url.scheme or url.netloc or not url.path:
                        target = None
                    else:
                        resolved = (self.root / name).parent.joinpath(unquote(url.path)).resolve()
                        target = resolved.relative_to(self.root).as_posix()
                except ValueError:
                    target = None
                indexed = target in self.docs
                self.hyperlinks.append(
                    {
                        "source": name,
                        "label": label,
                        "href": href,
                        "indexed_target": target if indexed else None,
                    }
                )
                if indexed and target != name:
                    self.edges[name].add(target)
                    self.edges[target].add(name)

    def alias_match(self, name, tokens):
        """True when a front-matter alias is covered by the query tokens."""
        for alias in self.docs[name].get("aliases", []):
            words = [
                word
                for word in re.findall(r"[a-z0-9]+", alias.lower())
                if word not in {"a", "an", "the"} and len(word) > 1
            ]
            if words and all(terms(word) & tokens for word in words):
                return True
        return False

    def title_match(self, name, tokens):
        """True when the filename stem terms are all present in the query."""
        title = terms(Path(name).stem)
        return bool(title) and title <= tokens

    def subject_match(self, name, tokens):
        """True when the filename or a front-matter alias is covered by the query."""
        return self.alias_match(name, tokens) or self.title_match(name, tokens)

    def catalog(self, tokens):
        """List entity names from matching folder facets (Gods/Alive, etc.)."""
        return catalog_rows(self.docs, tokens)

    def subject_rank(self, name, tokens):
        """Prefer alias hits over bare filename matches when ordering evidence."""
        if self.alias_match(name, tokens):
            return 2
        if self.title_match(name, tokens):
            return 1
        return 0

    def path_rank(self, name, tokens):
        """Prefer city notes that also match the non-city query terms."""
        city_terms = {"city", "cities", "citie", "town", "towns", "capital", "capitals"}
        if not (city_terms & tokens):
            return 0
        normalized = name.replace("\\", "/")
        lower = normalized.lower()
        if "/cities/" in lower or "/towns/" in lower or "/capitals/" in lower:
            boost = 2
        elif Path(name).stem.casefold().endswith((" city", " town")):
            boost = 1
        else:
            return 0
        entity = tokens - city_terms
        if not entity:
            return boost
        # Require the city note to mention the asked-about entity (e.g. Eiser).
        best = max(
            (len(entity & terms(passage)) for _, passage in self.docs[name]["lines"]),
            default=0,
        )
        if best <= 0 and not self.subject_match(name, entity):
            return 0
        return boost

    def corpus_concepts(self, tokens):
        """Return the subset of query concepts that appear somewhere in the vault."""
        wanted = concepts(tokens)
        if not wanted:
            return set()
        present = set()
        for doc in self.docs.values():
            for _, passage in doc["lines"]:
                present |= wanted & concepts(terms(passage))
                if present >= wanted:
                    return present
        return present

    def rank(self, name, tokens, weighted):
        """Score one document's best passage against the query tokens.

        Purpose:
            Provide overlap and optional history/connectivity bonus for ordering.
        """
        doc = self.docs[name]
        # best_line = line in doc with most shared concepts (not plural double-counts)
        number, passage = max(
            doc["lines"],
            key=lambda row: concept_overlap(tokens, terms(row[1])),
            default=(None, ""),
        )
        # overlap = |concepts(tokens) ∩ concepts(best_line)|
        # if weighted:
        #     bonus = (capped visits + capped neighbors + capped folder visits) / 60
        # else:
        #     bonus = 0
        bonus = (
            (
                min(doc["visits"], 5)
                + min(len(self.edges[name]), 5)
                + min(self.folders[doc["folder"]], 5)
            )
            / 60
            if weighted
            else 0
        )
        # return {file, line, passage, overlap, weight_bonus}
        return {
            "file": name,
            "line": number,
            "passage": passage,
            "overlap": concept_overlap(tokens, terms(passage)),
            "weight_bonus": bonus,
        }

    def search(self, files, tokens, weighted, identity, rules):
        """Search the selected files and return passage rows.

        Purpose:
            Produce the percepts the planner evaluates after each command.
        """
        # rows = []
        rows = []
        # for each selected file:
        for name in files:
            #     best = rank(file)
            best = self.rank(name, tokens, weighted)
            subject_note = self.subject_match(name, tokens)
            #     if normal lore search and filename is not a subject match:
            #         append best only
            if not identity and not rules and not subject_note:
                rows.append(best)
                continue
            #     else:  # identity, rules, or subject-titled/aliased note
            #         collect matching lines (optionally top-4 for rules)
            #         append those matches
            lines = self.docs[name]["lines"]
            matches = []
            # Rules on the subject note: keep the whole body so recovery clauses
            # at the end (e.g. long rest clearing exhaustion) are not dropped.
            keep_full_subject = bool(rules and subject_note)
            for number, passage in lines:
                stripped = passage.strip()
                if stripped in {"---", "aliases:"} or stripped.startswith("aliases:"):
                    continue
                if (
                    number > 0
                    and stripped.startswith("- ")
                    and len(stripped.split()) <= 3
                    and not (tokens & terms(passage))
                    and not keep_full_subject
                ):
                    # Skip short alias-list bullets like "- Angel" unless they match.
                    continue
                shared = tokens & terms(passage)
                row_num = table_row_number(stripped)
                wanted = query_numbers(tokens)
                row_hit = row_num is not None and row_num in wanted
                # Subject notes keep body/filename even when body omits the title.
                # Folder structure lines still need a token hit.
                if not shared and not row_hit:
                    if subject_note and number >= -1:
                        pass
                    elif keep_full_subject and number > 0 and stripped:
                        pass
                    else:
                        continue
                # Exact table-row asks ("87th outcome") beat generic "panic attack" rows.
                # Concept overlap avoids counting dragon+dragons as two hits.
                overlap = concept_overlap(tokens, terms(passage)) + (100 if row_hit else 0)
                matches.append(
                    {
                        **best,
                        "line": number,
                        "passage": passage,
                        "overlap": overlap,
                        "source_kind": (
                            "filename"
                            if number == -1
                            else "folder"
                            if isinstance(number, int) and number <= -100
                            else "body"
                        ),
                    }
                )
            if subject_note and not matches and best["line"] is not None:
                matches.append(best)
            if rules:
                matches.sort(
                    key=lambda row: (
                        0 if row["overlap"] >= 100 else 1,
                        0 if row.get("source_kind") == "body" else 1,
                        row["line"] if isinstance(row["line"], int) else 0,
                    )
                )
                rows.extend(matches if subject_note else matches[:8])
            else:
                matches.sort(
                    key=lambda row: (
                        -row["overlap"],
                        row["line"] if isinstance(row["line"], int) else 0,
                    )
                )
                rows.extend(matches)
        # return rows
        return rows

    def record_visits(self, inspected):
        """Increment visit counters for inspected files and their folders.

        Purpose:
            Persist exploration history used by weighted ranking on later queries.
        """
        # for each inspected file:
        #     visits[file] += 1
        for name in inspected:
            self.docs[name]["visits"] += 1
        # for each unique folder among those files:
        #     folder_visits[folder] += 1
        for folder in {self.docs[name]["folder"] for name in inspected}:
            self.folders[folder] += 1

    def save(self):
        """Write the JSON search map atomically.

        Purpose:
            Persist corpus path, visits, neighbors, and hyperlink records.
        """
        # state = {corpus, folders, documents, hyperlinks}
        state = {
            "corpus": str(self.root),
            "folders": self.folders,
            "documents": {
                name: {
                    "folder": doc["folder"],
                    "visits": doc["visits"],
                    "neighbors": sorted(self.edges[name]),
                }
                for name, doc in self.docs.items()
            },
            "hyperlinks": self.hyperlinks,
        }
        # write state to map_path.tmp
        temporary = self.map_path.with_suffix(self.map_path.suffix + ".tmp")
        temporary.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        # replace map_path with the temp file
        temporary.replace(self.map_path)
