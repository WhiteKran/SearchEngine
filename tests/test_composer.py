"""Unit tests for deterministic AnswerComposer behavior."""

import unittest

from lore.composer import AnswerComposer, clip_passage_for_query
from lore.planner import Planner


class ComposerTests(unittest.TestCase):
    def test_unsupported_message(self):
        plan = Planner().plan("the the the")
        answer = AnswerComposer().compose(plan, {"status": "unsupported", "results": []})
        self.assertIn("Ask a question", answer)

    def test_no_evidence_message(self):
        plan = Planner().plan("Where is the dragon coronation?")
        answer = AnswerComposer().compose(plan, {"status": "no_evidence", "results": []})
        self.assertIn("no matching passage", answer.lower())

    def test_found_lists_citation(self):
        plan = Planner().plan("What opens the Moon Gate?")
        result = {
            "status": "found",
            "results": [
                {
                    "file": "gate.md",
                    "line": 3,
                    "passage": "The silver key opens the Moon Gate.",
                    "overlap": 2,
                    "weight_bonus": 0,
                }
            ],
        }
        answer = AnswerComposer().compose(plan, result)
        self.assertIn("silver key", answer.lower())
        self.assertIn("gate.md", answer)

    def test_partial_support_message(self):
        plan = Planner().plan("Is the northern watchtower abandoned at dusk?")
        result = {
            "status": "partial_support",
            "results": [
                {
                    "file": "keeper.md",
                    "line": 3,
                    "passage": "The northern watchtower has stood abandoned since the last siege.",
                    "overlap": 3,
                    "weight_bonus": 0,
                }
            ],
        }
        answer = AnswerComposer().compose(plan, result)
        self.assertIn("partially supporting", answer.lower())
        self.assertIn("leads, not as a complete answer", answer.lower())

    def test_clip_passage_keeps_query_span(self):
        prefix = "color " * 200
        definition = (
            "they will lose all of their desires, then their memories and eventually "
            "they will become a mere shell of a person. When in this state they are "
            "called [[Hollows]], and can be commanded by any who imbues a soul fragment."
        )
        passage = prefix + definition
        clipped = clip_passage_for_query(passage, "What are hollows?", limit=400)
        self.assertIn("Hollows", clipped)
        self.assertIn("desires", clipped)
        self.assertLessEqual(len(clipped), 420)


if __name__ == "__main__":
    unittest.main()
