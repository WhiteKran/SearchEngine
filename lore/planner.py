"""Planner: decide how to search and when to stop."""

import re
from pathlib import Path

from lore.terms import terms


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
        tokens = sorted(terms(question))
        rules = mode == "rules" or (mode == "auto" and bool(
            terms(question) & {"rule", "rules", "ruling", "mechanic", "mechanics", "roll", "modifier"}
        ))
        if rules:
            tokens = sorted(set(tokens) - {"rule", "rules", "ruling", "mechanic", "mechanics"})
        identity = not rules and bool(re.match(r"^\s*who\s+(?:is|was|are|were)\b", question, re.I))
        return {
            "action": "search" if tokens else "unsupported",
            "terms": tokens,
            "seed_limit": 1,
            "result_limit": None if identity else (4 if rules else 2),
            "round_limit": 8 if identity else 3,
            "identity_lookup": identity,
            "rules_lookup": rules,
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
        actions = ["search_selected_files", "return_evidence", "return_no_evidence"]
        if pending_wiki:
            actions.append("follow_wikilink")
        if neighbors:
            actions.append("search_neighbors")
        if remaining:
            actions.append("search_next_seed")
        return actions

    def run(self, plan, explorer, weighted):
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
                stop if decision starts with return_
                else files = next_files
            record visits for inspected files
            return found or no_evidence with results and trace
        """
        tokens = set(plan["terms"])
        if not tokens:
            return {
                "status": "unsupported",
                "rounds": [],
                "inspected": [],
                "results": [],
                "available_actions": ["reject_unsupported_query"],
                "seeds": [],
            }

        def named(name):
            # True when the filename's content words are all present in the query.
            return bool(terms(Path(name).stem)) and terms(Path(name).stem) <= tokens

        def order(row):
            # Prefer subject-titled files, then higher overlap, then bonus, then path.
            subject = named(row["file"])
            return -subject, -row["overlap"], -row["weight_bonus"], row["file"]

        ranked = sorted(
            (explorer.rank(name, tokens, weighted) for name in explorer.docs),
            key=order,
        )
        seeds = [row["file"] for row in ranked if row["overlap"] or named(row["file"])]
        files = seeds[: plan["seed_limit"]]
        inspected = set()
        evidence = []
        rounds = []
        for number in range(1, plan["round_limit"] + 1):
            rows = explorer.search(
                files, tokens, weighted, plan["identity_lookup"], plan["rules_lookup"]
            )
            inspected.update(files)
            evidence.extend(
                row
                for row in rows
                if row["line"] is not None
                and (row["overlap"] >= min(2, len(tokens)) or named(row["file"]))
            )
            evidence.sort(key=order)
            best = evidence[0]["overlap"] if evidence else 0
            neighbors = sorted(
                {target for name in inspected for target in explorer.edges[name]} - inspected
            )
            remaining = [name for name in seeds if name not in inspected]
            next_files = (neighbors or remaining)[: plan["seed_limit"]]
            pending_wiki = sorted(
                {target for name in files for target in explorer.wiki_targets[name]} - inspected,
                key=lambda name: (not named(name), name),
            )
            if pending_wiki:
                next_files = pending_wiki[: plan["seed_limit"]]
            if (
                best == len(tokens)
                and not pending_wiki
                and not (plan["identity_lookup"] or plan["rules_lookup"])
            ):
                decision = "return_full_term_match"
            elif not next_files:
                decision = "return_search_exhausted"
            elif number == plan["round_limit"]:
                decision = "return_round_limit"
            else:
                decision = (
                    "follow_wikilink"
                    if pending_wiki
                    else "search_neighbors"
                    if neighbors
                    else "search_next_seed"
                )
            continuing = not decision.startswith("return_")
            rounds.append(
                {
                    "round": number,
                    "searched": files,
                    "passages": rows,
                    "best_overlap": best,
                    "query_term_count": len(tokens),
                    "decision": decision,
                    "next_files": next_files if continuing else [],
                    "available_actions": self.available_actions(
                        plan, inspected, seeds, explorer
                    ),
                }
            )
            if not continuing:
                break
            files = next_files
        explorer.record_visits(inspected)
        return {
            "status": "found" if evidence else "no_evidence",
            "rounds": rounds,
            "inspected": sorted(inspected),
            "results": evidence[: plan["result_limit"]],
            "available_actions": self.available_actions(plan, inspected, seeds, explorer),
            "seeds": seeds[:12],
        }
