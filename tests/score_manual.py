"""Manual human scoring for retrieval quality.

Scores (enter integers 0-5 unless you choose another scale consistently):
  correctness  - Did the agent reach the right terminal outcome for this question?
                 (found / no_evidence / unsupported as appropriate)
  accuracy     - Of the passages it returned, how accurate/on-topic are they?
  depth        - How much of the useful evidence from the corpus did it retrieve?
                 (coverage of relevant facts, not just one lucky line)

Usage:
  python tests/score_manual.py
  python tests/score_manual.py --question "Where was the Phoenix Crown lost?"
  python tests/score_manual.py --corpus sample --map baseline/scratch-score.json

Results append to evidence/manual-scores.jsonl
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lore.agent import run_agent  # noqa: E402

OUT = ROOT / "evidence" / "manual-scores.jsonl"

DEFAULT_CASES = [
    "Where was the Phoenix Crown lost?",
    "Where is the dragon coronation?",
    "Who is Schmebulock?",
]


def ask_score(label: str) -> int:
    """Prompt until the user enters an integer score from 0 to 5.

    Purpose:
        Collect one human rating for correctness, accuracy, or depth.

    Pseudocode:
        loop:
            read input for label
            if value is int in 0..5: return it
            else print help and retry
    """
    while True:
        raw = input(f"  {label} (0-5): ").strip()
        try:
            value = int(raw)
        except ValueError:
            print("    Enter an integer from 0 to 5.")
            continue
        if 0 <= value <= 5:
            return value
        print("    Enter an integer from 0 to 5.")


def show_payload(payload: dict) -> None:
    """Print a short reviewable summary of one agent run.

    Purpose:
        Give the scorer enough context without dumping the full JSON.

    Pseudocode:
        print status, elapsed_ms, graph_visits, decisions
        print answer
        print each returned passage with file/line
    """
    print(f"\nStatus: {payload['status']}")
    print(f"Elapsed ms: {payload['elapsed_ms']} | Graph visits: {payload['graph_visits']}")
    print(f"Decisions: {[row['decision'] for row in payload['rounds']]}")
    print("\nAnswer:")
    print(payload["answer"])
    print("\nRetrieved passages:")
    if not payload["results"]:
        print("  (none)")
    for i, row in enumerate(payload["results"], 1):
        print(f"  [{i}] {row['file']}, line {row['line']} (overlap={row['overlap']})")
        print(f"      {row['passage'][:240]}")


def score_one(question: str, corpus: Path, map_path: Path, rebuild: bool) -> dict:
    """Run the agent once, collect human scores, and return a score record.

    Purpose:
        Produce one retained human evaluation row for later analysis.

    Pseudocode:
        payload = run_agent(question, ...)
        show_payload(payload)
        correctness, accuracy, depth = ask_score each
        notes = optional free text
        return record with question, status, scores, metrics, timestamp
    """
    payload = run_agent(
        question,
        corpus=corpus,
        map_path=map_path,
        rebuild=rebuild,
        model=None,
    )
    show_payload(payload)
    print("\nEnter scores:")
    correctness = ask_score("correctness")
    accuracy = ask_score("accuracy")
    depth = ask_score("depth")
    notes = input("  notes (optional): ").strip()
    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "question": question,
        "status": payload["status"],
        "elapsed_ms": payload["elapsed_ms"],
        "graph_visits": payload["graph_visits"],
        "result_count": len(payload["results"]),
        "scores": {
            "correctness": correctness,
            "accuracy": accuracy,
            "depth": depth,
        },
        "notes": notes,
        "inspected": payload["inspected"],
        "top_passages": [
            {"file": row["file"], "line": row["line"], "overlap": row["overlap"]}
            for row in payload["results"]
        ],
    }


def main() -> None:
    """Interactive manual scoring session.

    Purpose:
        Let a human rate agent retrieval quality on chosen questions.

    Pseudocode:
        parse optional --question / --corpus / --map
        choose questions (one flag value or the default list)
        for each question:
            record = score_one(...)
            append record as JSON line to evidence/manual-scores.jsonl
        print where scores were saved
    """
    parser = argparse.ArgumentParser(description="Manually score lore retrieval quality.")
    parser.add_argument("--question", help="Score a single question instead of the defaults")
    parser.add_argument("--corpus", type=Path, default=ROOT / "sample")
    parser.add_argument("--map", type=Path, default=ROOT / "baseline" / "scratch-score.json")
    parser.add_argument("--rebuild", action="store_true", default=True)
    args = parser.parse_args()

    questions = [args.question] if args.question else DEFAULT_CASES
    OUT.parent.mkdir(parents=True, exist_ok=True)
    print("Manual scoring for lore retrieval")
    print("correctness = right terminal outcome")
    print("accuracy    = returned passages are on-topic / factual for the question")
    print("depth       = how much of the useful evidence was retrieved\n")

    for question in questions:
        print("=" * 72)
        print(f"Question: {question}")
        record = score_one(question, args.corpus, args.map, rebuild=True)
        with OUT.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
        print(
            f"Saved scores: correctness={record['scores']['correctness']}, "
            f"accuracy={record['scores']['accuracy']}, depth={record['scores']['depth']}"
        )

    print(f"\nAll scores appended to {OUT}")


if __name__ == "__main__":
    main()
