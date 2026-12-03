"""Run the evaluation set on the revised agent.

Preserves evidence/vertical-slice/ as the frozen U0-HW-11 baseline.
Writes comparable revised results under evidence/evaluation/ (or --out).
Defaults to compiled answers; pass --model to compose with an LLM like main.py.

Examples:
  python baseline/run_evaluation.py
  python baseline/run_evaluation.py --cases baseline/evaluation_cases_expanded.json --out evidence/evaluation-expanded
  python baseline/run_evaluation.py --cases baseline/evaluation_cases_expanded.json --out evidence/evaluation-expanded --model qwen2.5:7b
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
from datetime import datetime, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lore.agent import run_agent  # noqa: E402
from lore.llm import (  # noqa: E402
    default_model_name,
    default_timeout_seconds,
    set_llm_backend,
)

DEFAULT_CASES_PATH = ROOT / "baseline" / "evaluation_cases.json"
BASELINE_SUMMARY = ROOT / "evidence" / "vertical-slice" / "baseline-summary.json"
DEFAULT_OUT_DIR = ROOT / "evidence" / "evaluation"


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """Load simple KEY=VALUE pairs from .env into os.environ if unset."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = value


def load_cases(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def text_blob(payload: dict) -> str:
    return " ".join(row["passage"].lower() for row in payload["results"])


def files_blob(payload: dict) -> str:
    return "\n".join(row["file"] for row in payload["results"])


def condition_met(case: dict, payload: dict) -> bool:
    # Obscure probes: score by gold hit only; may or may not succeed.
    if case.get("bucket") == "obscure_probe" or case.get("kind") == "obscure_probe":
        hit = gold_hit(case, payload)
        return bool(hit)

    # Expected hits: retrieving the gold file/terms is enough even if status
    # is partial_support (incomplete concept coverage on an otherwise correct note).
    if case.get("bucket") == "expected_hit":
        hit = gold_hit(case, payload)
        return bool(hit) and payload["status"] in {"found", "partial_support"}

    # False-claim traps: succeed when forbidden phrases are not affirmed.
    if case.get("kind") == "false_claim":
        forbidden = case.get("forbidden_terms") or []
        blob = text_blob(payload)
        return not any(term.lower() in blob for term in forbidden)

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
    if case.get("kind") == "false_claim":
        return None
    if (
        case.get("expected_status") in {"no_evidence", "unsupported"}
        and case.get("bucket") != "obscure_probe"
        and case.get("expect_success") is not False
    ):
        return None
    if not payload.get("results"):
        if case.get("bucket") == "obscure_probe" or case.get("kind") == "obscure_probe":
            return False
        return None
    gold_files = case.get("gold_files") or []
    gold_terms = case.get("gold_terms") or []
    file_hit = any(path in files_blob(payload) for path in gold_files) if gold_files else False
    term_hit = (
        any(term.lower() in text_blob(payload) for term in gold_terms) if gold_terms else False
    )
    if gold_files or gold_terms:
        return file_hit or term_hit
    return None


def run_case(
    case: dict,
    weighted: bool,
    *,
    model: str | None = None,
    llm_timeout: int = 300,
) -> tuple[dict, dict]:
    corpus = ROOT / case["corpus"]
    tag = "weighted" if weighted else "unweighted"
    map_path = ROOT / "baseline" / f"scratch-eval-{tag}-{case['id']}.json"
    if map_path.exists():
        map_path.unlink()
    weight_flag = "" if weighted else " --unweighted"
    if model:
        model_flag = f" --model {model}"
    else:
        model_flag = " --compiled"
    command = (
        f'python main.py "{case["question"]}" --corpus {case["corpus"]} '
        f'--map baseline/scratch-eval-{tag}-{case["id"]}.json --rebuild{model_flag}{weight_flag}'
    )
    payload = run_agent(
        case["question"],
        corpus=corpus,
        map_path=map_path,
        rebuild=True,
        weighted=weighted,
        model=model,
        compose_answer=True,
        llm_timeout=llm_timeout,
    )
    met = condition_met(case, payload)
    hit = gold_hit(case, payload)
    row = {
        "case_id": case["id"],
        "bucket": case.get("bucket"),
        "kind": case["kind"],
        "question": case["question"],
        "command": command,
        "weighted": weighted,
        "expected_status": case.get("expected_status"),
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


def retain_case(case: dict, command: str, payload: dict, weighted: bool, out_dir: Path) -> None:
    tag = "weighted" if weighted else "unweighted"
    case_record = {**case}
    raw_path = out_dir / f"{tag}_{case['id']}.json"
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
        (out_dir / f"{tag}_{case['id']}-visits.json").write_text(
            json.dumps(slim, indent=2) + "\n", encoding="utf-8"
        )


def summarize(rows: list[dict]) -> dict:
    elapsed = [row["elapsed_ms"] for row in rows]
    visits = [row["graph_visits"] for row in rows]
    hits = [row["gold_hit"] for row in rows if row["gold_hit"] is not None]
    by_bucket: dict[str, list[dict]] = {}
    for row in rows:
        bucket = row.get("bucket") or "unspecified"
        by_bucket.setdefault(bucket, []).append(row)
    bucket_metrics = {}
    for bucket, group in by_bucket.items():
        bucket_hits = [row["gold_hit"] for row in group if row["gold_hit"] is not None]
        bucket_metrics[bucket] = {
            "case_count": len(group),
            "task_success_rate": round(
                sum(row["success_condition_met"] for row in group) / len(group), 3
            ),
            "gold_hit_rate": (
                round(sum(bucket_hits) / len(bucket_hits), 3) if bucket_hits else None
            ),
            "mean_graph_visits": round(
                statistics.mean(row["graph_visits"] for row in group), 2
            ),
        }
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
        "by_bucket": bucket_metrics,
    }


def baseline_comparison(revised_rows: list[dict], cases: list[dict]) -> list[dict]:
    if not BASELINE_SUMMARY.exists():
        return []
    baseline = json.loads(BASELINE_SUMMARY.read_text(encoding="utf-8"))
    by_id = {row["case_id"]: row for row in baseline["cases"]}
    case_by_id = {case["id"]: case for case in cases}
    comparisons = []
    for row in revised_rows:
        case = case_by_id.get(row["case_id"])
        if not case:
            continue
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
    load_dotenv()
    parser = argparse.ArgumentParser(description="Run lore-agent evaluation cases.")
    parser.add_argument(
        "--cases",
        type=Path,
        default=DEFAULT_CASES_PATH,
        help="Path to evaluation cases JSON (default: baseline/evaluation_cases.json)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help="Output directory for retained JSON (default: evidence/evaluation)",
    )
    parser.add_argument(
        "--weighted-only",
        action="store_true",
        help="Skip the unweighted rerun (faster for large case sets).",
    )
    parser.add_argument(
        "--backend",
        choices=("openai", "ollama"),
        default=None,
        help="LLM backend when composing answers (same as main.py)",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="LLM model for answer composition (default: compiled / no LLM)",
    )
    parser.add_argument(
        "--llm-timeout",
        type=int,
        default=default_timeout_seconds(300),
        help="Seconds to wait for each LLM compose call",
    )
    parser.add_argument(
        "--compiled",
        action="store_true",
        help="Force deterministic answers even if --model / .env would otherwise apply",
    )
    parser.add_argument(
        "--use-env-model",
        action="store_true",
        help="Use the default .env model when --model is omitted (off by default)",
    )
    args = parser.parse_args()

    if args.backend:
        try:
            set_llm_backend(args.backend)
        except ValueError as exc:
            raise SystemExit(f"Error: {exc}") from exc
    if args.compiled:
        model = None
    elif args.model is not None:
        model = args.model
    elif args.use_env_model:
        model = default_model_name()
    else:
        model = None

    cases_path = args.cases if args.cases.is_absolute() else ROOT / args.cases
    out_dir = args.out if args.out.is_absolute() else ROOT / args.out
    out_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    cases = load_cases(cases_path)
    if len(cases) < 6:
        raise SystemExit(f"{cases_path} must define at least six retained cases")

    print(
        f"answer_mode_default={'llm:' + model if model else 'compiled'} "
        f"cases={len(cases)} out={out_dir}"
    )

    weighted_rows = []
    for case in cases:
        row, payload = run_case(
            case, weighted=True, model=model, llm_timeout=args.llm_timeout
        )
        retain_case(case, row["command"], payload, weighted=True, out_dir=out_dir)
        weighted_rows.append(row)

    unweighted_rows = []
    if not args.weighted_only:
        for case in cases:
            row, payload = run_case(
                case, weighted=False, model=model, llm_timeout=args.llm_timeout
            )
            retain_case(case, row["command"], payload, weighted=False, out_dir=out_dir)
            unweighted_rows.append(row)

    comparison = baseline_comparison(weighted_rows, cases)
    summary = {
        "generated_at_utc": stamp,
        "cases_path": str(cases_path.relative_to(ROOT)).replace("\\", "/"),
        "out_dir": str(out_dir.relative_to(ROOT)).replace("\\", "/"),
        "answer_mode": "llm" if model else "compiled",
        "model": model,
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
            "expected_hit_rate": {
                "definition": "task_success_rate restricted to bucket=expected_hit.",
                "direction": "higher is better",
            },
            "expected_failure_rate": {
                "definition": (
                    "task_success_rate restricted to bucket=expected_failure "
                    "(correct rejection / non-affirmation)."
                ),
                "direction": "higher is better",
            },
            "obscure_hit_rate": {
                "definition": (
                    "Fraction of obscure_probe cases that retrieved gold terms/files. "
                    "Informational; not a deployment bar by itself."
                ),
                "direction": "higher is better, but expected to be incomplete",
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
            "metrics": summarize(unweighted_rows) if unweighted_rows else None,
        },
        "baseline_to_revised": comparison,
    }
    (out_dir / "evaluation-summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
