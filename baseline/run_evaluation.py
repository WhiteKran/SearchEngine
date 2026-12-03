"""Run the HW-12 evaluation set on the revised agent.

Preserves evidence/vertical-slice/ as the frozen U0-HW-11 baseline.
Writes comparable revised results under evidence/evaluation/.
Does not call Ollama.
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

CASES_PATH = ROOT / "baseline" / "evaluation_cases.json"
BASELINE_SUMMARY = ROOT / "evidence" / "vertical-slice" / "baseline-summary.json"
OUT_DIR = ROOT / "evidence" / "evaluation"


def load_cases() -> list[dict]:
    return json.loads(CASES_PATH.read_text(encoding="utf-8"))


def text_blob(payload: dict) -> str:
    return " ".join(row["passage"].lower() for row in payload["results"])


def files_blob(payload: dict) -> str:
    return "\n".join(row["file"] for row in payload["results"])


def condition_met(case: dict, payload: dict) -> bool:
    if case.get("expect_success") is False:
        # Explicit difficult case: success means gold terms appear (usually unmet).
        terms = case.get("gold_terms") or []
        blob = text_blob(payload)
        return payload["status"] in {"found", "partial_support"} and all(
            term.lower() in blob for term in terms
        )
    if payload["status"] != case["expected_status"]:
        return False
    gold_files = case.get("gold_files") or []
    if gold_files:
        observed = files_blob(payload)
        if not any(path in observed for path in gold_files):
            return False
    gold_terms = case.get("gold_terms") or []
    if gold_terms:
        blob = text_blob(payload)
        if not any(term.lower() in blob for term in gold_terms):
            return False
    if case["expected_status"] == "no_evidence":
        return not payload["results"]
    if case["expected_status"] == "unsupported":
        return True
    return True


def gold_hit(case: dict, payload: dict) -> bool | None:
    """Solution-quality hit for cases that return passages; None if N/A."""
    if case["expected_status"] in {"no_evidence", "unsupported"}:
        return None
    if case.get("gold_files"):
        return any(path in files_blob(payload) for path in case["gold_files"])
    if case.get("gold_terms"):
        blob = text_blob(payload)
        return any(term.lower() in blob for term in case["gold_terms"])
    return None


def run_case(case: dict, weighted: bool) -> tuple[dict, dict]:
    corpus = ROOT / case["corpus"]
    tag = "weighted" if weighted else "unweighted"
    map_path = ROOT / "baseline" / f"scratch-eval-{tag}-{case['id']}.json"
    if map_path.exists():
        map_path.unlink()
    weight_flag = "" if weighted else " --unweighted"
    command = (
        f'python main.py "{case["question"]}" --corpus {case["corpus"]} '
        f'--map baseline/scratch-eval-{tag}-{case["id"]}.json --rebuild{weight_flag}'
    )
    payload = run_agent(
        case["question"],
        corpus=corpus,
        map_path=map_path,
        rebuild=True,
        weighted=weighted,
        model=None,
    )
    met = condition_met(case, payload)
    hit = gold_hit(case, payload)
    row = {
        "case_id": case["id"],
        "kind": case["kind"],
        "question": case["question"],
        "command": command,
        "weighted": weighted,
        "expected_status": case["expected_status"],
        "observed_status": payload["status"],
        "success_condition": case["success_condition"],
        "success_condition_met": met,
        "gold_hit": hit,
        "elapsed_ms": payload["elapsed_ms"],
        "graph_visits": payload["graph_visits"],
        "indexed_documents": payload["indexed_documents"],
        "result_count": len(payload["results"]),
        "answer_mode": payload["answer_mode"],
        "terminal_decisions": [round_row["decision"] for round_row in payload["rounds"]],
        "top_file": payload["results"][0]["file"] if payload["results"] else None,
    }
    return row, payload


def retain_case(case: dict, command: str, payload: dict, weighted: bool) -> None:
    tag = "weighted" if weighted else "unweighted"
    case_record = {**case}
    raw_path = OUT_DIR / f"{tag}_{case['id']}.json"
    raw_path.write_text(
        json.dumps({"case": case_record, "command": command, "payload": payload}, indent=2)
        + "\n",
        encoding="utf-8",
    )
    map_path = ROOT / "baseline" / f"scratch-eval-{tag}-{case['id']}.json"
    if map_path.exists() and payload["inspected"]:
        state = json.loads(map_path.read_text(encoding="utf-8"))
        slim = {
            "corpus": case["corpus"],
            "weighted": weighted,
            "inspected_visits": {
                name: state.get("documents", {}).get(name, {}).get("visits")
                for name in payload["inspected"]
            },
        }
        (OUT_DIR / f"{tag}_{case['id']}-visits.json").write_text(
            json.dumps(slim, indent=2) + "\n", encoding="utf-8"
        )


def summarize(rows: list[dict]) -> dict:
    elapsed = [row["elapsed_ms"] for row in rows]
    visits = [row["graph_visits"] for row in rows]
    hits = [row["gold_hit"] for row in rows if row["gold_hit"] is not None]
    return {
        "case_count": len(rows),
        "task_success_rate": round(
            sum(row["success_condition_met"] for row in rows) / len(rows), 3
        ),
        "gold_hit_rate": round(sum(hits) / len(hits), 3) if hits else None,
        "median_elapsed_ms": statistics.median(elapsed),
        "p95_elapsed_ms": sorted(elapsed)[max(0, int(round(0.95 * (len(elapsed) - 1))))],
        "mean_graph_visits": round(statistics.mean(visits), 2),
        "max_graph_visits": max(visits),
    }


def baseline_comparison(revised_rows: list[dict]) -> list[dict]:
    if not BASELINE_SUMMARY.exists():
        return []
    baseline = json.loads(BASELINE_SUMMARY.read_text(encoding="utf-8"))
    by_id = {row["case_id"]: row for row in baseline["cases"]}
    comparisons = []
    for row in revised_rows:
        case = next(c for c in load_cases() if c["id"] == row["case_id"])
        base_id = case.get("baseline_case_id")
        if not base_id or base_id not in by_id:
            continue
        old = by_id[base_id]
        comparisons.append(
            {
                "case_id": row["case_id"],
                "baseline_status": old["observed_status"],
                "revised_status": row["observed_status"],
                "baseline_graph_visits": old["graph_visits"],
                "revised_graph_visits": row["graph_visits"],
                "graph_visits_delta": row["graph_visits"] - old["graph_visits"],
                "baseline_elapsed_ms": old["elapsed_ms"],
                "revised_elapsed_ms": row["elapsed_ms"],
                "baseline_success": old["success_condition_met"],
                "revised_success": row["success_condition_met"],
            }
        )
    return comparisons


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    cases = load_cases()
    if len(cases) < 6:
        raise SystemExit("evaluation_cases.json must define at least six retained cases")

    weighted_rows = []
    for case in cases:
        row, payload = run_case(case, weighted=True)
        retain_case(case, row["command"], payload, weighted=True)
        weighted_rows.append(row)

    unweighted_rows = []
    for case in cases:
        row, payload = run_case(case, weighted=False)
        retain_case(case, row["command"], payload, weighted=False)
        unweighted_rows.append(row)

    comparison = baseline_comparison(weighted_rows)
    summary = {
        "generated_at_utc": stamp,
        "refinement": {
            "motivated_by": (
                "U0-HW-11 dragon-coronation baseline spent three graph visits on disease/list "
                "distractor wikilinks after a weak one-term seed. Re-measurement after plural "
                "expansion showed dragon+dragons counted as overlap 2 on Dragons.md alone, and "
                "any subject-title hit forced status=found even when coronation had 0 vault hits."
            ),
            "change": (
                "Score acceptance with morph-collapsed concepts (no plural double-count); terminate "
                "with no_evidence via return_absent_query_concepts when any non-identity query "
                "concept is missing from the corpus; require strong subject coverage for lore seeds; "
                "label incomplete concept coverage partial_support instead of found."
            ),
            "expected_effect": (
                "Absent-fact queries whose distinctive terms are missing from the vault return "
                "no_evidence with zero graph visits; ordinary supported lookups stay found; "
                "incomplete but corpus-supported hits stay partial_support."
            ),
            "baseline_preserved": "evidence/vertical-slice/baseline-summary.json",
        },
        "measure_definitions": {
            "task_success_rate": {
                "definition": "Fraction of retained cases meeting the case-specific success_condition.",
                "direction": "higher is better",
            },
            "gold_hit_rate": {
                "definition": (
                    "Fraction of passage-returning cases whose top results include a gold file "
                    "path or at least one gold keyword."
                ),
                "direction": "higher is better",
            },
            "median_elapsed_ms": {
                "definition": "Median wall-clock milliseconds for a cold rebuild query.",
                "direction": "lower is better",
            },
            "p95_elapsed_ms": {
                "definition": "95th-percentile wall-clock milliseconds across retained cases.",
                "direction": "lower is better",
            },
            "mean_graph_visits": {
                "definition": "Mean number of distinct Markdown files inspected per query.",
                "direction": "lower is better at equal task success",
            },
        },
        "weighted": {
            "cases": weighted_rows,
            "metrics": summarize(weighted_rows),
        },
        "unweighted": {
            "cases": unweighted_rows,
            "metrics": summarize(unweighted_rows),
        },
        "baseline_to_revised": comparison,
    }
    (OUT_DIR / "evaluation-summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
