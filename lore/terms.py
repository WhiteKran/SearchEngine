"""Query-term helpers shared by planner, explorer, and composer."""

import re

# Common English words removed so ranking focuses on content words.
STOP = set(
    "a an the what which who where when why how is are was were does do did "
    "of to for at in with can tell me about and or if so not no yes "
    "there here their they them this that these those then than "
    "into from over under out up down on off by as be been being "
    "have has had will would could should may might must "
    "many much some any all each every own other such very just only "
    "also more most less least also again still already "
    "my your his her its our their who whom whose "
    "happens happen happened "
    "same".split()
)

# Morphological families so orphan title matches still work (dies ↔ death).
MORPH_GROUPS = (
    frozenset({"die", "dies", "died", "dying", "dead", "death", "deaths"}),
    frozenset({"child", "children"}),
    frozenset({"city", "cities", "citie", "town", "towns"}),
    frozenset({"alive", "living", "live", "lives", "alives"}),
    frozenset({"false", "fake", "fakes"}),
    frozenset({"pc", "pcs"}),
    frozenset({"npc", "npcs"}),
    frozenset(
        {
            "attune",
            "attunes",
            "attuned",
            "attuning",
            "attunement",
            "attunements",
        }
    ),
)


def terms(text):
    """Turn free text into a set of content tokens.

    Purpose:
        Normalize a question or passage into comparable tokens for overlap ranking.

    Pseudocode:
        lower = lowercase(text), strip possessives
        words = find all letter/digit runs in lower
        drop STOP words and single-letter tokens
        add light singular/plural variants so attack/attacks align
        union morphological families (die/death, city/cities, ...)
        return set(words)
    """
    normalized = re.sub(r"'s\b", " ", text.lower())
    # 87th / 1st / 2nd / 3rd -> 87 / 1 / 2 / 3 so table-row queries match "| 87 |".
    normalized = re.sub(r"\b(\d+)(?:st|nd|rd|th)\b", r"\1", normalized)
    base = {
        token
        for token in re.findall(r"[a-z0-9]+", normalized)
        if token not in STOP and len(token) > 1
    }
    expanded = set(base)
    for token in base:
        if len(token) > 3 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
            expanded.add(token[:-1])
        elif len(token) > 3 and not token.endswith("s"):
            expanded.add(token + "s")
    for group in MORPH_GROUPS:
        if expanded & group:
            expanded |= group
    return expanded


def concept_key(token: str) -> str:
    """Collapse plural/morph variants to one ranking concept."""
    for group in MORPH_GROUPS:
        if token in group:
            return min(group)
    if len(token) > 3 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
        return token[:-1]
    return token


def concepts(tokens) -> set[str]:
    """Distinct content concepts in a token set (no plural double-count)."""
    return {concept_key(token) for token in tokens}


def concept_overlap(left, right) -> int:
    """Count shared concepts between two token sets."""
    return len(concepts(left) & concepts(right))
