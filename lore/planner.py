"""Planner: decide how to search and when to stop."""

import re
import time
from pathlib import Path

from lore.structure import normalize_question
from lore.terms import concept_overlap, concepts, terms


class Planner:
    """Chooses search settings and drives the bounded explore loop.

    The planner does not read files itself. It builds a plan from the question,
    then repeatedly asks the Explorer to search selected files, scores accumulated
    evidence, and picks the next action (follow a wikilink, visit a neighbor,
    try another seed, or return).
    """

    def plan(self, question, mode="auto"):
        """Build the initial search plan from a natural-language question.

        Purpose:
            Extract query terms and decide lore vs rules vs identity lookup.

        Pseudocode:
            tokens = content terms from question
            if mode is rules OR question mentions rule words:
                mark rules_lookup and drop rule-ish tokens
            if question starts with "who is/was/...":
                mark identity_lookup
            if tokens empty:
                action = unsupported
            else:
                action = search
            return plan with seed/result/round limits
        """
        question = normalize_question(question)
        tokens = sorted(terms(question))
        how_works = bool(
            re.search(
                r"\bhow\s+(?:does|do|is|are)\b[\s\w'/-]{0,48}\bworks?\b"
                r"|\brules?\s+for\b"
                r"|\bmechanic(?:s)?\s+(?:for|of)\b",
                question,
                re.I,
            )
        )
        # "87th outcome of a panic attack" / "row 12 on the panic table"
        table_row_ask = bool(
            re.search(
                r"\b\d+(?:st|nd|rd|th)?\b[\s\w']{0,24}\b(?:outcome|entry|result|row|effect)s?\b"
                r"|\b(?:outcome|entry|result|row|effect)s?\s+(?:number\s+|#\s*)?\d+\b",
                question,
                re.I,
            )
        )
        rules = mode == "rules" or (mode == "auto" and (
            how_works
            or table_row_ask
            or bool(
                terms(question)
                & {"rule", "rules", "ruling", "mechanic", "mechanics", "roll", "modifier"}
            )
        ))
        if rules:
            tokens = sorted(set(tokens) - {"rule", "rules", "ruling", "mechanic", "mechanics"})
        identity = not rules and bool(re.match(r"^\s*who\s+(?:is|was|are|were)\b", question, re.I))
        # "How many planes are there?" is a folder census. "How many X can Y ..." is a
        # numeric limit / capacity question (attunement cap, spell slots, etc.).
        count_phrase = bool(
            re.search(r"\bhow\s*many\b|\bnumber of\b|\bcount of\b|\bcount\b", question, re.I)
        )
        capacity_limit = bool(
            re.search(
                r"\bhow\s*many\b[\s\w'\"/-]{0,96}\b(?:can|could|may|must|should)\b",
                question,
                re.I,
            )
        )
        count = (not rules and not identity and count_phrase and not capacity_limit)
        # Catalog = list/count a category. Do not treat yes/no "is X the name of Y"
        # or incidental "name" as a vault-wide Names-folder dump.
        yes_no = bool(
            re.match(r"^\s*(?:is|are|was|were|does|do|did|can|could)\b", question, re.I)
        )
        name_list = bool(
            re.search(
                r"\b(?:what|which)\b[\s\w']{0,48}\bnames?\b"
                r"|\bnames?\s+of\b"
                r"|\blist\b[\s\w']{0,24}\bnames?\b",
                question,
                re.I,
            )
        )
        catalog = (not rules and not identity) and (
            count
            or bool(set(tokens) & {"list", "lists"})
            or (name_list and not yes_no)
        )
        # Yes/no / judgment questions: retrieve evidence, let the LLM pick
        # how to evaluate (path structure vs explicit claim vs insufficient).
        evaluate = (not rules and not catalog) and (
            yes_no
            or bool(
                re.search(
                    r"\b(?:true or false|yes or no|confirm whether)\b",
                    question,
                    re.I,
                )
            )
        )
        return {
            "action": "search" if tokens else "unsupported",
            "terms": tokens,
            "seed_limit": 1,
            # Rules/how-it-works need the full subject note, not a 4–5 line clip.
            "result_limit": None if (identity or catalog or rules) else 5,
            "round_limit": 8 if identity else 3,
            "identity_lookup": identity,
            "rules_lookup": rules,
            "catalog_lookup": catalog,
            "count_lookup": count,
            "evaluate_lookup": evaluate,
        }

    def available_actions(self, plan, inspected, seeds, explorer):
        """List legal next moves given current inspected files.

        Purpose:
            Make the agent's options inspectable for traces and debugging.

        Pseudocode:
            if plan is unsupported:
                return [reject_unsupported_query]
            neighbors = linked files not yet inspected
            remaining = unused seeds
            pending_wiki = wikilink targets not yet inspected
            start with [search_selected_files, return_evidence, return_no_evidence]
            add follow_wikilink / search_neighbors / search_next_seed when available
            return action list
        """
        if plan["action"] == "unsupported":
            return ["reject_unsupported_query"]
        neighbors = sorted(
            {target for name in inspected for target in explorer.edges[name]} - inspected
        )
        remaining = [name for name in seeds if name not in inspected]
        pending_wiki = sorted(
            {target for name in inspected for target in explorer.wiki_targets[name]} - inspected
        )
        actions = [
            "search_selected_files",
            "return_evidence",
            "return_partial_support",
            "return_no_evidence",
        ]
        if pending_wiki:
            actions.append("follow_wikilink")
        if neighbors:
            actions.append("search_neighbors")
        if remaining:
            actions.append("search_next_seed")
        return actions

    def run(self, plan, explorer, weighted, on_round=None, step_delay=0.0):
        """Execute the explore loop until a terminal decision.

        Purpose:
            Search seeds and linked neighbors under the round budget, then return
            cited evidence or a no-evidence / unsupported status.

        Pseudocode:
            if no query terms:
                return unsupported
            rank all docs by overlap (+ optional history bonus)
            seeds = docs with overlap or matching filename
            files = first seed(s)
            for round in 1..round_limit:
                passages = explorer.search(files, ...)
                keep qualifying passages as evidence
                choose next_files from wikilinks, neighbors, or remaining seeds
                decide: return_full_term_match | return_search_exhausted |
                        return_round_limit | follow_wikilink |
                        search_neighbors | search_next_seed
                record round trace
                optionally call on_round(event) for live graph tracing
                stop if decision starts with return_
                else files = next_files
            record visits for inspected files
            return found, partial_support, or no_evidence with results and trace
        """
        tokens = set(plan["terms"])

        def emit(event):
            if on_round is None:
                return
            on_round(event)
            if step_delay and step_delay > 0:
                time.sleep(step_delay)

        if not tokens:
            result = {
                "status": "unsupported",
                "rounds": [],
                "inspected": [],
                "results": [],
                "available_actions": ["reject_unsupported_query"],
                "seeds": [],
            }
            emit(
                {
                    "event": "terminal",
                    "status": "unsupported",
                    "searched": [],
                    "next_files": [],
                    "from_files": [],
                    "decision": "reject_unsupported_query",
                    "round": 0,
                }
            )
            return result

        query_concepts = concepts(tokens)
        accept = min(2, len(query_concepts))

        # If a Rules note is the subject, prefer rules search over a catalog dump
        # (e.g. "how many ... attune" must not become a Time-folder census).
        if plan.get("catalog_lookup") and not plan.get("identity_lookup"):
            rules_subjects = [
                name
                for name in explorer.docs
                if name.replace("\\", "/").startswith("Rules/")
                and explorer.subject_match(name, tokens)
            ]
            if rules_subjects:
                plan = {
                    **plan,
                    "catalog_lookup": False,
                    "count_lookup": False,
                    "rules_lookup": True,
                    "result_limit": None,
                }

        # Absent distinctive concepts (e.g. "coronation" with 0 vault hits) should
        # not return a related subject page as a successful answer.
        if not plan.get("identity_lookup") and not plan.get("catalog_lookup"):
            present = explorer.corpus_concepts(tokens)
            absent = sorted(query_concepts - present)
            if absent:
                result = {
                    "status": "no_evidence",
                    "rounds": [
                        {
                            "round": 1,
                            "searched": [],
                            "passages": [],
                            "best_overlap": 0,
                            "query_term_count": len(tokens),
                            "query_concept_count": len(query_concepts),
                            "absent_concepts": absent,
                            "decision": "return_absent_query_concepts",
                            "next_files": [],
                            "available_actions": ["return_no_evidence"],
                        }
                    ],
                    "inspected": [],
                    "results": [],
                    "available_actions": ["return_no_evidence"],
                    "seeds": [],
                }
                emit(
                    {
                        "event": "round",
                        "round": 1,
                        "searched": [],
                        "from_files": [],
                        "next_files": [],
                        "decision": "return_absent_query_concepts",
                        "status": "no_evidence",
                        "absent_concepts": absent,
                    }
                )
                return result

        if plan.get("catalog_lookup"):
            catalog = explorer.catalog(tokens)
            if catalog:
                inspected = sorted({row["file"] for row in catalog})
                explorer.record_visits(inspected)
                result = {
                    "status": "found",
                    "rounds": [
                        {
                            "round": 1,
                            "searched": inspected[:12],
                            "passages": catalog[:12],
                            "best_overlap": max(row["overlap"] for row in catalog),
                            "query_term_count": len(tokens),
                            "decision": "return_catalog",
                            "next_files": [],
                            "available_actions": ["return_evidence"],
                        }
                    ],
                    "inspected": inspected,
                    "results": catalog,
                    "available_actions": ["return_evidence"],
                    "seeds": inspected[:12],
                }
                emit(
                    {
                        "event": "round",
                        "round": 1,
                        "searched": inspected[:12],
                        "from_files": [],
                        "next_files": [],
                        "decision": "return_catalog",
                        "status": "found",
                    }
                )
                return result

        def named(name):
            # Filename stem or Obsidian front-matter alias covered by the query.
            return explorer.subject_match(name, tokens)

        def strong_subject(name):
            """Subject seed only when the title covers enough query concepts."""
            if not named(name):
                return False
            # Rules/identity asks are about the titled subject; light verbs like
            # "work" should not block Exhaustion.md / Schmebulock.md seeds.
            if plan.get("rules_lookup") or plan.get("identity_lookup"):
                return True
            title = terms(Path(name).stem)
            covered = concept_overlap(title, tokens)
            return covered >= accept or concepts(title) >= query_concepts

        def order(row):
            # City-folder notes win city queries; then alias/title, overlap, bonus.
            return (
                -explorer.path_rank(row["file"], tokens),
                -explorer.subject_rank(row["file"], tokens),
                -row["overlap"],
                -row["weight_bonus"],
                row["file"],
            )

        ranked = sorted(
            (explorer.rank(name, tokens, weighted) for name in explorer.docs),
            key=order,
        )
        # Only explore seeds that meet concept acceptance or a strong subject
        # title/alias. Weak one-term distractors are skipped so absent-fact
        # queries do not burn the round budget on lists.
        seeds = [
            row["file"]
            for row in ranked
            if row["overlap"] >= accept or strong_subject(row["file"])
        ]
        if not seeds:
            result = {
                "status": "no_evidence",
                "rounds": [
                    {
                        "round": 1,
                        "searched": [],
                        "passages": [],
                        "best_overlap": 0,
                        "query_term_count": len(tokens),
                        "decision": "return_no_viable_seeds",
                        "next_files": [],
                        "available_actions": ["return_no_evidence"],
                    }
                ],
                "inspected": [],
                "results": [],
                "available_actions": ["return_no_evidence"],
                "seeds": [],
            }
            emit(
                {
                    "event": "round",
                    "round": 1,
                    "searched": [],
                    "from_files": [],
                    "next_files": [],
                    "decision": "return_no_viable_seeds",
                    "status": "no_evidence",
                }
            )
            return result
        files = seeds[: plan["seed_limit"]]
        inspected = set()
        evidence = []
        rounds = []
        previous_files = []
        for number in range(1, plan["round_limit"] + 1):
            rows = explorer.search(
                files, tokens, weighted, plan["identity_lookup"], plan["rules_lookup"]
            )
            inspected.update(files)
            evidence.extend(
                row
                for row in rows
                if row["line"] is not None
                and (row["overlap"] >= accept or named(row["file"]))
            )
            evidence.sort(key=order)
            best = evidence[0]["overlap"] if evidence else 0
            neighbors = {
                target for name in inspected for target in explorer.edges[name]
            } - inspected
            remaining = [name for name in seeds if name not in inspected]
            pending_wiki = {
                target for name in files for target in explorer.wiki_targets[name]
            } - inspected
            named_wiki = [name for name in pending_wiki if strong_subject(name)]

            def frontier_key(name):
                row = explorer.rank(name, tokens, weighted)
                return (
                    -explorer.path_rank(name, tokens),
                    -explorer.subject_rank(name, tokens),
                    -row["overlap"],
                    -row["weight_bonus"],
                    name,
                )

            def label_for(name):
                if name in pending_wiki:
                    return "follow_wikilink"
                if name in neighbors:
                    return "search_neighbors"
                return "search_next_seed"

            # Prefer strong subject wikilinks; otherwise pick the strongest linked
            # note or unused seed by concept overlap so city pages like Belvenia
            # beat generic continent hops from a race overview.
            if named_wiki:
                next_files = sorted(named_wiki, key=frontier_key)[: plan["seed_limit"]]
                frontier = "follow_wikilink"
            elif best < accept and remaining:
                next_files = remaining[: plan["seed_limit"]]
                frontier = "search_next_seed"
            else:
                linked = sorted(pending_wiki | neighbors, key=frontier_key)
                strong_linked = [
                    name
                    for name in linked
                    if explorer.rank(name, tokens, weighted)["overlap"] >= accept
                    or strong_subject(name)
                ]
                pool = strong_linked or linked or remaining
                next_files = pool[: plan["seed_limit"]]
                frontier = label_for(next_files[0]) if next_files else None

            strong_unvisited = [
                name
                for name in set(pending_wiki) | neighbors | set(remaining)
                if explorer.rank(name, tokens, weighted)["overlap"] >= accept
                or strong_subject(name)
            ]
            subject_hit = any(named(name) for name in inspected)
            if plan["rules_lookup"] and subject_hit:
                # How-it-works answers should stay on the subject rules note
                # instead of wandering into incidental exhaustion mentions.
                decision = "return_rules_subject"
            elif (
                best >= len(query_concepts)
                and not named_wiki
                and not strong_unvisited
                and not (plan["identity_lookup"] or plan["rules_lookup"])
            ):
                decision = "return_full_term_match"
            elif not next_files:
                decision = "return_search_exhausted"
            elif number == plan["round_limit"]:
                decision = "return_round_limit"
            else:
                decision = frontier
            continuing = not decision.startswith("return_")
            round_row = {
                "round": number,
                "searched": list(files),
                "passages": rows,
                "best_overlap": best,
                "query_term_count": len(tokens),
                "query_concept_count": len(query_concepts),
                "decision": decision,
                "next_files": next_files if continuing else [],
                "available_actions": self.available_actions(
                    plan, inspected, seeds, explorer
                ),
            }
            rounds.append(round_row)
            path_edges = []
            seen_edges = set()

            def linked(src, dst):
                return dst in explorer.edges.get(src, set()) or dst in explorer.wiki_targets.get(
                    src, set()
                )

            def add_edge(src, dst):
                key = (src, dst) if src <= dst else (dst, src)
                if key in seen_edges or src == dst:
                    return
                if linked(src, dst):
                    seen_edges.add(key)
                    path_edges.append({"source": src, "target": dst})

            # Connect this round's files back to any already-visited neighbor.
            # Neighbor picks can come from earlier inspected notes, not only
            # previous_files (e.g. Crown -> Divine Relics while standing on Phoenix).
            prior = set(previous_files) | (inspected - set(files))
            for dst in files:
                for src in prior:
                    add_edge(src, dst)
            # Frontier edges: prefer current files, else any inspected link.
            if continuing:
                for dst in next_files:
                    matched = False
                    for src in files:
                        if linked(src, dst):
                            add_edge(src, dst)
                            matched = True
                    if not matched:
                        for src in inspected:
                            add_edge(src, dst)
            emit(
                {
                    "event": "round",
                    "round": number,
                    "searched": list(files),
                    "from_files": list(previous_files),
                    "next_files": list(next_files) if continuing else [],
                    "decision": decision,
                    "path_edges": path_edges,
                    "best_overlap": best,
                    "inspected": sorted(inspected),
                }
            )
            if not continuing:
                break
            previous_files = list(files)
            files = next_files
        explorer.record_visits(inspected)

        def evidence_concepts():
            covered = set()
            for row in evidence:
                covered |= concepts(terms(row["passage"]))
                covered |= concepts(terms(Path(row["file"]).stem))
            return covered & query_concepts

        covered = evidence_concepts() if evidence else set()
        if not evidence:
            status = "no_evidence"
        elif plan["identity_lookup"] and any(named(row["file"]) for row in evidence):
            # Identity stub notes count as found even when the body is sparse.
            status = "found"
        elif covered >= query_concepts:
            status = "found"
        elif plan["identity_lookup"]:
            status = "found"
        else:
            status = "partial_support"
        results = evidence if plan["result_limit"] is None else evidence[: plan["result_limit"]]
        if plan.get("rules_lookup"):
            # Exact table-row hits first, then subject note in reading order.
            results = sorted(
                results,
                key=lambda row: (
                    0 if row.get("overlap", 0) >= 100 else 1,
                    0 if named(row["file"]) else 1,
                    row["file"],
                    row["line"] if isinstance(row["line"], int) else 10**9,
                ),
            )
        result = {
            "status": status,
            "rounds": rounds,
            "inspected": sorted(inspected),
            "results": results,
            "available_actions": self.available_actions(plan, inspected, seeds, explorer),
            "seeds": seeds[:12],
        }
        emit(
            {
                "event": "terminal",
                "status": status,
                "searched": list(files),
                "from_files": list(previous_files),
                "next_files": [],
                "decision": rounds[-1]["decision"] if rounds else "return_no_evidence",
                "round": rounds[-1]["round"] if rounds else 0,
                "inspected": sorted(inspected),
                "top_files": [row["file"] for row in results[:5]],
            }
        )
        return result
