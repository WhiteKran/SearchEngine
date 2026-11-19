"""Query-term helpers shared by planner, explorer, and composer."""

import re

# Common English words removed so ranking focuses on content words.
STOP = set(
    "a an the what which who where when why how is are was were does do did "
    "of to for at in with can tell me about and".split()
)


def terms(text):
    """Turn free text into a set of content tokens.

    Purpose:
        Normalize a question or passage into comparable tokens for overlap ranking.

    Pseudocode:
        lower = lowercase(text)
        words = find all letter/digit runs in lower
        return set(words) minus STOP words
    """
    return set(re.findall(r"[a-z0-9]+", text.lower())) - STOP
