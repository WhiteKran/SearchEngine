"""Run and retain the three vertical-slice baseline cases.

Uses the production vault corpus with a dedicated scratch map.
Does not call Ollama.

NOTE: evidence/vertical-slice/ is the frozen U0-HW-11 comparison baseline.
Prefer python baseline/run_evaluation.py for revised-agent measurement so this
directory is not overwritten accidentally.
"""

from __future__ import annotations

import json
import statistics
from datetime import datetime, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lore.agent import run_agent  # noqa: E402

CASES = [
    {
        "id": "supported_phoenix_crown",
        "question": "Where was the Phoenix Crown lost?",
        "corpus": ROOT / "sample",
        "expected_status": "found",
        "success_condition": "status=found and a returned passage mentions Phaedra or War of the Stars",
        "kind": "supported",
    },
    {
        "id": "unsuccessful_dragon_coronation",
        "question": "Where is the dragon coronation?",
        "corpus": ROOT / "sample",
        "expected_status": "no_evidence",
        "success_condition": "status=no_evidence because the vault has no coronation fact",
        "kind": "unsuccessful",
    },
    {
        "id": "unsupported_stopwords",
        "question": "the the the",
        "corpus": ROOT / "sample",
        "expected_status": "unsupported",
        "success_condition": "status=unsupported for a stopword-only query",
        "kind": "unsupported",
    },
]


def passage_ok(case_id: str, payload: dict) -> bool:
    if case_id == "supported_phoenix_crown":
        text = " ".join(row["passage"].lower() for row in payload["results"])
        return payload["status"] == "found" and ("phaedra" in text or "war of the stars" in text)
    if case_id == "unsuccessful_dragon_coronation":
        return payload["status"] == "no_evidence" and not payload["results"]
    if case_id == "unsupported_stopwords":
        return payload["status"] == "unsupported"
    return False


def main() -> None:
    out_dir = ROOT / "evidence" / "vertical-slice"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    rows = []
    for case in CASES:
        map_path = ROOT / "baseline" / f"scratch-{case['id']}.json"
        if map_path.exists():
            map_path.unlink()
        command = (
            f'python main.py "{case["question"]}" --corpus sample '
            f'--map baseline/scratch-{case["id"]}.json --rebuild'
        )
        payload = run_agent(
            case["question"],
            corpus=case["corpus"],
            map_path=map_path,
            rebuild=True,
            model=None,
        )
        met = passage_ok(case["id"], payload)
        row = {
            "case_id": case["id"],
            "kind": case["kind"],
            "question": case["question"],
            "command": command,
            "expected_status": case["expected_status"],
            "observed_status": payload["status"],
            "success_condition": case["success_condition"],
            "success_condition_met": met,
            "elapsed_ms": payload["elapsed_ms"],
            "graph_visits": payload["graph_visits"],
            "indexed_documents": payload["indexed_documents"],
            "result_count": len(payload["results"]),
            "answer_mode": payload["answer_mode"],
            "terminal_decisions": [round_row["decision"] for round_row in payload["rounds"]],
        }
        rows.append(row)
        raw_path = out_dir / f"{case['id']}.json"
        case_record = {**case, "corpus": str(case["corpus"].relative_to(ROOT))}
        raw_path.write_text(json.dumps({"case": case_record, "command": command, "payload": payload},
                                       indent=2) + "\n", encoding="utf-8")
        # Retain only visit effects for inspected files (not the full vault map).
        if map_path.exists() and payload["inspected"]:
            state = json.loads(map_path.read_text(encoding="utf-8"))
            slim = {
                "corpus": "sample",
                "inspected_visits": {
                    name: state.get("documents", {}).get(name, {}).get("visits")
                    for name in payload["inspected"]
                },
            }
            (out_dir / f"{case['id']}-visits.json").write_text(
                json.dumps(slim, indent=2) + "\n", encoding="utf-8")


    elapsed = [row["elapsed_ms"] for row in rows]
    visits = [row["graph_visits"] for row in rows]
    summary = {
        "generated_at_utc": stamp,
        "cases": rows,
        "metrics": {
            "median_elapsed_ms": statistics.median(elapsed),
            "max_elapsed_ms": max(elapsed),
            "mean_graph_visits": round(statistics.mean(visits), 2),
            "success_rate": round(sum(row["success_condition_met"] for row in rows) / len(rows), 3),
        },
        "design_change_supported_by_results": (
            "On the full vault, lexical no-evidence search still spends graph visits on weak "
            "partial overlaps (dragon coronation visited distractors). Next checkpoint: add an "
            "explicit partial-support / low-confidence terminal status when best overlap stays "
            "below the acceptance threshold after the round budget, and prefer subject-title "
            "seeds more strongly before expanding disease/list distractors."
        ),
    }
    (out_dir / "baseline-summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
