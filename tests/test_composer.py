"""Unit tests for deterministic AnswerComposer behavior."""

import unittest

from lore.composer import AnswerComposer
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


if __name__ == "__main__":
    unittest.main()
