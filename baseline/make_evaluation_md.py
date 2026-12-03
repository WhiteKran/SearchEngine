"""Sync evaluation Markdown with the latest expanded evidence summary.

The polished submission report is `werner-daniel-project-evaluation.md`.
This script refreshes live metrics in that report from
`evidence/evaluation-expanded/evaluation-summary.json`, then copies it to
`werner-daniel-project-evaluation.generated.md` so the generated draft stays
in sync.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPANDED_SUMMARY_PATH = ROOT / "evidence" / "evaluation-expanded" / "evaluation-summary.json"
LEGACY_SUMMARY_PATH = ROOT / "evidence" / "evaluation" / "evaluation-summary.json"
POLISHED = ROOT / "werner-daniel-project-evaluation.md"
GENERATED = ROOT / "werner-daniel-project-evaluation.generated.md"
BASELINE = json.loads(
    (ROOT / "evidence" / "vertical-slice" / "baseline-summary.json").read_text(encoding="utf-8")
)


def load_summary() -> dict:
    path = EXPANDED_SUMMARY_PATH if EXPANDED_SUMMARY_PATH.exists() else LEGACY_SUMMARY_PATH
    return json.loads(path.read_text(encoding="utf-8"))


def git_info() -> tuple[str, str]:
    def run(args: list[str]) -> str:
        try:
            completed = subprocess.run(
                ["git", "-c", "safe.directory=D:/Senior_Year/CS-4300/Final", *args],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            return (completed.stdout or "").strip()
        except OSError:
            return ""

    commit = run(["rev-parse", "HEAD"])
    dirty = run(["status", "--porcelain"])
    if dirty:
        commit = f"{commit} (plus uncommitted evaluation refinements; re-run after commit)"
    if not commit or commit.startswith(" "):
        commit = "NO_COMMIT_YET"
    remote = run(["remote", "get-url", "origin"]) or "LOCAL_ONLY_NO_REMOTE"
    ssh = re.match(r"git@([^:]+):(.+?)(?:\.git)?$", remote)
    if ssh:
        remote = f"https://{ssh.group(1)}/{ssh.group(2)}"
    elif remote.endswith(".git"):
        remote = remote[:-4]
    return commit, remote


def fmt_ms(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".") if isinstance(value, float) else str(value)


def refresh_polished(text: str, summary: dict, commit: str, remote: str) -> str:
    """Patch live fields in the polished report; keep hand-written narrative."""
    metrics = summary["weighted"]["metrics"]
    by_bucket = metrics.get("by_bucket") or {}
    answer_mode = summary.get("answer_mode") or "compiled"
    median = metrics["median_elapsed_ms"]
    p95 = metrics["p95_elapsed_ms"]
    median_s = fmt_ms(median)
    p95_s = fmt_ms(p95)

    text = re.sub(
        r"(- \*\*Repository URL:\*\* ).*",
        rf"\1{remote}",
        text,
        count=1,
    )
    text = re.sub(
        r"(- \*\*Submitted commit:\*\* `)[^`]+(`)",
        rf"\g<1>{commit}\2",
        text,
        count=1,
    )

    replacements = {
        r"(`task_success_rate` = \*\*)[^*]+(\*\*)": rf"\g<1>{metrics['task_success_rate']}\2",
        r"(`gold_hit_rate` = \*\*)[^*]+(\*\*)": rf"\g<1>{metrics['gold_hit_rate']}\2",
        r"(`mean_graph_visits` = \*\*)[^*]+(\*\*)": rf"\g<1>{metrics['mean_graph_visits']}\2",
        r"(`max_graph_visits` = \*\*)[^*]+(\*\*)": rf"\g<1>{metrics['max_graph_visits']}\2",
    }
    for pattern, repl in replacements.items():
        text = re.sub(pattern, repl, text, count=1)

    mode_note = " (compiled / no LLM)" if answer_mode == "compiled" else f" ({answer_mode})"
    text = re.sub(
        r"(`median_elapsed_ms` = \*\*)[^*]+(\*\*)(?:\s*\([^)]*\))?",
        rf"\g<1>{median_s} ms\2{mode_note}",
        text,
        count=1,
    )
    text = re.sub(
        r"(`p95_elapsed_ms` = \*\*)[^*]+(\*\*)",
        rf"\g<1>{p95_s} ms\2",
        text,
        count=1,
    )

    # Bucket table body rows
    bucket_lines = []
    for bucket in ("expected_hit", "expected_failure", "obscure_probe"):
        row = by_bucket.get(bucket)
        if not row:
            continue
        bucket_lines.append(
            f"| `{bucket}` | {row['case_count']} | {row['task_success_rate']} | "
            f"{row['gold_hit_rate']} | {row['mean_graph_visits']} |"
        )
    if bucket_lines:
        text = re.sub(
            r"(\| Bucket \| Cases \| Success rate \| Gold-hit rate \| Mean visits \|\n"
            r"\| --- \| ---: \| ---: \| ---: \| ---: \|\n)(?:\|.*\n)+",
            r"\1" + "\n".join(bucket_lines) + "\n",
            text,
            count=1,
        )

    # Narrative median mentions tied to compiled rerun
    text = re.sub(
        r"median query latency was \*\*[^*]+\*\*",
        f"median query latency was **{median_s} ms**",
        text,
        count=1,
    )
    text = re.sub(
        r"Latest compiled median \*\*[^*]+\*\*",
        f"Latest compiled median **{median_s} ms**",
        text,
        count=1,
    )
    text = re.sub(
        r"Compiled median on the latest no-LLM rerun is \*\*[^*]+\*\*",
        f"Compiled median on the latest no-LLM rerun is **{median_s} ms**",
        text,
        count=1,
    )
    text = re.sub(
        r"Compiled median latency was [0-9.]+ ms",
        f"Compiled median latency was {median_s} ms",
        text,
        count=1,
    )
    text = re.sub(
        r"\| Median \*\*compiled\*\* response time below 1 second \| Latest compiled median \*\*[^*]+\*\*",
        f"| Median **compiled** response time below 1 second | Latest compiled median **{median_s} ms**",
        text,
        count=1,
    )

    # Definition criteria table: overall success / rejection rows from live metrics
    fail_rate = by_bucket.get("expected_failure", {}).get("task_success_rate")
    if fail_rate is not None:
        pct = int(round(fail_rate * 100)) if abs(fail_rate * 100 - round(fail_rate * 100)) < 1e-9 else fail_rate
        text = re.sub(
            r"(\| At least 80% correct no-evidence / rejection responses \| )[^|]+(\|)",
            rf"\g<1>{pct}% on expected-failure cases \2",
            text,
            count=1,
        )

    success = metrics["task_success_rate"]
    success_pct = int(round(success * 100)) if abs(success * 100 - round(success * 100)) < 1e-9 else success
    text = re.sub(
        r"(\| At least 80% overall case success \| )[^|]+(\|)",
        rf"\g<1>{success_pct}% **retrieval** success \2",
        text,
        count=1,
    )
    text = re.sub(
        r"(\| At least 12 labeled evaluation cases \| )[^|]+(\|)",
        rf"\g<1>{metrics['case_count']} cases \2",
        text,
        count=1,
    )

    # Baseline freeze stamp (informational)
    text = re.sub(
        r"(generated )[0-9T:Z-]+",
        rf"\g<1>{BASELINE.get('generated_at_utc', '')}",
        text,
        count=1,
    )

    return text


def rebuild_case_tables(text: str, summary: dict) -> str:
    """Replace the three bucket case tables from live weighted cases."""
    cases_catalog = json.loads(
        (ROOT / "baseline" / "evaluation_cases_expanded.json").read_text(encoding="utf-8")
    )
    questions = {case["id"]: case["question"] for case in cases_catalog}
    weighted_cases = summary["weighted"]["cases"]

    def table_for(bucket: str) -> str:
        rows = [c for c in weighted_cases if c.get("bucket") == bucket]
        lines = [
            "| Case | Question | Status | Success | Gold hit | Visits |",
            "| --- | --- | --- | --- | --- | ---: |",
        ]
        for case in rows:
            q = questions.get(case["case_id"], case.get("question", ""))
            lines.append(
                f"| `{case['case_id']}` | {q} | {case['observed_status']} | "
                f"{case['success_condition_met']} | {case['gold_hit']} | {case['graph_visits']} |"
            )
        return "\n".join(lines) + "\n"

    mapping = {
        "Expected hits (10)": "expected_hit",
        "Expected failures (10)": "expected_failure",
        "Obscure probes (20)": "obscure_probe",
    }
    for title, bucket in mapping.items():
        pattern = (
            rf"(### {re.escape(title)}\n\n)"
            r"\| Case \| Question \| Status \| Success \| Gold hit \| Visits \|\n"
            r"\| --- \| --- \| --- \| --- \| --- \| ---: \|\n"
            r"(?:\|.*\n)+"
        )
        text = re.sub(pattern, rf"\1{table_for(bucket)}", text, count=1)
    return text


def main() -> None:
    if not POLISHED.is_file():
        raise SystemExit(f"Missing polished report: {POLISHED}")

    summary = load_summary()
    commit, remote = git_info()
    text = POLISHED.read_text(encoding="utf-8")
    text = refresh_polished(text, summary, commit, remote)
    text = rebuild_case_tables(text, summary)

    POLISHED.write_text(text, encoding="utf-8")
    GENERATED.write_text(text, encoding="utf-8")
    print(POLISHED)
    print(GENERATED)
    print(
        f"Synced polished + generated from {summary.get('answer_mode', 'compiled')} "
        f"summary @ {summary.get('generated_at_utc')}"
    )


if __name__ == "__main__":
    main()
