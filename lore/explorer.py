"""Explorer: read the Markdown corpus and maintain the search map."""

from collections import defaultdict
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from lore.terms import terms

LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
WIKI = re.compile(r"!?\[\[([^\]\n]+)\]\]")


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

        Pseudocode:
            load previous map unless rebuild
            reject map if it belongs to a different corpus root
            for each *.md under root:
                store folder, links, wiki links, searchable lines, visits
            build undirected edges from markdown links and wikilinks
            keep wiki_targets for planner follow-wikilink decisions
        """
        self.root = root.resolve()
        self.map_path = map_path
        previous = (
            json.loads(map_path.read_text(encoding="utf-8"))
            if map_path.exists() and not rebuild
            else {}
        )
        if previous and previous.get("corpus") != str(self.root):
            raise ValueError("Map belongs to a different corpus. Use a different map or --rebuild.")
        self.docs = {}
        self.folders = {}
        for path in sorted(self.root.rglob("*.md")):
            if not path.is_file() or not path.resolve().is_relative_to(self.root):
                continue
            name = path.relative_to(self.root).as_posix()
            folder = Path(name).parent.as_posix()
            raw = path.read_text(encoding="utf-8-sig")
            self.docs[name] = {
                "folder": folder,
                "links": LINK.findall(raw),
                "wiki": WIKI.findall(raw),
                "lines": [
                    (i, line.strip())
                    for i, line in enumerate(raw.splitlines(), 1)
                    if line.strip()
                    and not line.lstrip().startswith("#")
                    and not LINK.search(line)
                ],
                "visits": previous.get("documents", {}).get(name, {}).get("visits", 0),
            }
            self.folders[folder] = previous.get("folders", {}).get(folder, 0)
        self.edges = {name: set() for name in self.docs}
        self.hyperlinks = []
        self.wiki_targets = {name: set() for name in self.docs}
        by_stem = defaultdict(list)
        by_path = defaultdict(list)
        for name in self.docs:
            by_stem[Path(name).stem.casefold()].append(name)
            by_path[name.casefold()].append(name)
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

    def rank(self, name, tokens, weighted):
        """Score one document's best passage against the query tokens.

        Purpose:
            Provide overlap and optional history/connectivity bonus for ordering.

        Pseudocode:
            best_line = line in doc with most shared tokens
            overlap = |tokens ∩ terms(best_line)|
            if weighted:
                bonus = (capped visits + capped neighbors + capped folder visits) / 60
            else:
                bonus = 0
            return {file, line, passage, overlap, weight_bonus}
        """
        doc = self.docs[name]
        number, passage = max(
            doc["lines"],
            key=lambda row: len(tokens & terms(row[1])),
            default=(None, ""),
        )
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
        return {
            "file": name,
            "line": number,
            "passage": passage,
            "overlap": len(tokens & terms(passage)),
            "weight_bonus": bonus,
        }

    def search(self, files, tokens, weighted, identity, rules):
        """Search the selected files and return passage rows.

        Purpose:
            Produce the percepts the planner evaluates after each command.

        Pseudocode:
            rows = []
            for each selected file:
                best = rank(file)
                if normal lore search and filename is not a subject match:
                    append best only
                else:  # identity, rules, or subject-titled note
                    collect matching lines (optionally top-4 for rules)
                    append those matches
            return rows
        """
        rows = []
        for name in files:
            best = self.rank(name, tokens, weighted)
            title = terms(Path(name).stem)
            subject_note = bool(title) and title <= tokens
            if not identity and not rules and not subject_note:
                rows.append(best)
                continue
            lines = self.docs[name]["lines"]
            matches = [
                {
                    **best,
                    "line": number,
                    "passage": passage,
                    "overlap": len(tokens & terms(passage)),
                }
                for number, passage in lines
                if subject_note or tokens & terms(passage)
            ]
            rows.extend(
                matches
                if not rules
                else sorted(matches, key=lambda row: -row["overlap"])[:4]
            )
        return rows

    def record_visits(self, inspected):
        """Increment visit counters for inspected files and their folders.

        Purpose:
            Persist exploration history used by weighted ranking on later queries.

        Pseudocode:
            for each inspected file:
                visits[file] += 1
            for each unique folder among those files:
                folder_visits[folder] += 1
        """
        for name in inspected:
            self.docs[name]["visits"] += 1
        for folder in {self.docs[name]["folder"] for name in inspected}:
            self.folders[folder] += 1

    def save(self):
        """Write the JSON search map atomically.

        Purpose:
            Persist corpus path, visits, neighbors, and hyperlink records.

        Pseudocode:
            state = {corpus, folders, documents, hyperlinks}
            write state to map_path.tmp
            replace map_path with the temp file
        """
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
        temporary = self.map_path.with_suffix(self.map_path.suffix + ".tmp")
        temporary.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.map_path)
