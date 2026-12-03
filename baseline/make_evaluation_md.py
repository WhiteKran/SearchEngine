"""Build the project-evaluation Markdown report for local PDF compilation.

Uses the expanded 40-case suite as the primary result set, and keeps the
frozen U0-HW-11 baseline comparison from the original shared cases.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPANDED_SUMMARY_PATH = ROOT / "evidence" / "evaluation-expanded" / "evaluation-summary.json"
LEGACY_SUMMARY_PATH = ROOT / "evidence" / "evaluation" / "evaluation-summary.json"
CASES_PATH = ROOT / "baseline" / "evaluation_cases_expanded.json"
BASELINE = json.loads(
    (ROOT / "evidence" / "vertical-slice" / "baseline-summary.json").read_text(encoding="utf-8")
)


def load_summary() -> tuple[dict, Path]:
    if EXPANDED_SUMMARY_PATH.exists():
        return (
            json.loads(EXPANDED_SUMMARY_PATH.read_text(encoding="utf-8")),
            ROOT / "evidence" / "evaluation-expanded",
        )
    return (
        json.loads(LEGACY_SUMMARY_PATH.read_text(encoding="utf-8")),
        ROOT / "evidence" / "evaluation",
    )


def load_case(evidence_dir: Path, case_id: str) -> dict:
    path = evidence_dir / f"weighted_{case_id}.json"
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


def bucket_rows(cases: list[dict], bucket: str) -> list[dict]:
    return [case for case in cases if case.get("bucket") == bucket]


def main() -> None:
    commit, remote = git_info()
    summary, evidence_dir = load_summary()
    weighted = summary["weighted"]
    metrics = weighted["metrics"]
    cases_catalog = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    questions_by_id = {case["id"]: case["question"] for case in cases_catalog}

    # Prefer expanded case IDs for examples; fall back to legacy IDs.
    success_ids = [
        case["case_id"]
        for case in weighted["cases"]
        if case.get("bucket") == "expected_hit" and case["success_condition_met"]
    ]
    fail_ids = [
        case["case_id"]
        for case in weighted["cases"]
        if case.get("bucket") == "expected_failure" and not case["success_condition_met"]
    ] or [
        case["case_id"]
        for case in weighted["cases"]
        if case.get("bucket") == "expected_failure"
    ]
    obscure_misses = [
        case["case_id"]
        for case in weighted["cases"]
        if case.get("bucket") == "obscure_probe" and not case["success_condition_met"]
    ]

    def safe_load(case_id: str) -> dict | None:
        path = evidence_dir / f"weighted_{case_id}.json"
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    example_success = [safe_load(case_id) for case_id in success_ids[:2]]
    example_success = [row for row in example_success if row]
    example_fail = [safe_load(case_id) for case_id in fail_ids[:2]]
    example_fail = [row for row in example_fail if row]
    if obscure_misses:
        extra_fail = safe_load(obscure_misses[0])
        if extra_fail:
            example_fail.append(extra_fail)

    by_bucket = metrics.get("by_bucket") or {}
    lines: list[str] = [
        "# Project Evaluation: Lore-file Retrieval Agent",
        "",
        "- **Name:** Daniel Werner",
        f"- **Repository URL:** {remote}",
        f"- **Submitted commit:** `{commit}`",
        "- **Course checkpoint:** U0 agent evaluation and refinement",
        "",
        "## 1. Exact evaluation command",
        "",
        "```powershell",
        "cd D:\\Senior_Year\\CS-4300\\Final",
        "python --version   # requires Python 3.10+",
        "python -m unittest discover -s tests -v",
        "python baseline/run_evaluation.py --cases baseline/evaluation_cases_expanded.json "
        "--out evidence/evaluation-expanded --weighted-only",
        "python baseline/run_baseline.py   # frozen U0-HW-11 baseline; do not overwrite",
        "python baseline/make_evaluation_md.py",
        "```",
        "",
        "Case catalog: `baseline/evaluation_cases_expanded.md` "
        "(10 expected hits, 10 expected failures, 20 obscure probes).",
        "",
        "Compile this Markdown to PDF yourself (for example Pandoc):",
        "",
        "```powershell",
        "pandoc werner-daniel-project-evaluation.md -o werner-daniel-project-evaluation.pdf",
        "```",
        "",
        "## 2. Implemented refinement",
        "",
        f"**Motivated by U0-HW-11:** {summary['refinement']['motivated_by']}",
        "",
        f"**Change:** {summary['refinement']['change']}",
        "",
        f"**Expected effect:** {summary['refinement']['expected_effect']}",
        "",
        "Comparable baseline preserved at "
        "`evidence/vertical-slice/baseline-summary.json` "
        f"(generated {BASELINE['generated_at_utc']}; "
        f"success_rate={BASELINE['metrics']['success_rate']}, "
        f"mean_graph_visits={BASELINE['metrics']['mean_graph_visits']}). "
        "Shared HW-11 cases remain comparable under `baseline_to_revised`.",
        "",
        "## 3. Measure definitions",
        "",
        "| Measure | Definition | Direction |",
        "| --- | --- | --- |",
    ]

    for name, spec in summary["measure_definitions"].items():
        lines.append(f"| `{name}` | {spec['definition']} | {spec['direction']} |")

    lines.extend(
        [
            "",
            "## 4. Expanded result table (40 cases)",
            "",
            f"Aggregates on **{metrics['case_count']}** retained cases:",
            "",
            f"- `task_success_rate` = **{metrics['task_success_rate']}**",
            f"- `gold_hit_rate` = **{metrics['gold_hit_rate']}**",
            f"- `median_elapsed_ms` = **{metrics['median_elapsed_ms']}**",
            f"- `p95_elapsed_ms` = **{metrics['p95_elapsed_ms']}**",
            f"- `mean_graph_visits` = **{metrics['mean_graph_visits']}**",
            f"- `max_graph_visits` = **{metrics['max_graph_visits']}**",
            "",
        ]
    )

    if by_bucket:
        lines.extend(
            [
                "### Bucket summary",
                "",
                "| Bucket | Cases | Success rate | Gold-hit rate | Mean visits |",
                "| --- | ---: | ---: | ---: | ---: |",
            ]
        )
        for bucket in ("expected_hit", "expected_failure", "obscure_probe"):
            row = by_bucket.get(bucket)
            if not row:
                continue
            lines.append(
                f"| `{bucket}` | {row['case_count']} | {row['task_success_rate']} | "
                f"{row['gold_hit_rate']} | {row['mean_graph_visits']} |"
            )
        lines.append("")

    for bucket, title in (
        ("expected_hit", "Expected hits (10)"),
        ("expected_failure", "Expected failures (10)"),
        ("obscure_probe", "Obscure probes (20)"),
    ):
        lines.extend(
            [
                f"### {title}",
                "",
                "| Case | Question | Status | Success | Gold hit | Visits |",
                "| --- | --- | --- | --- | --- | ---: |",
            ]
        )
        for case in bucket_rows(weighted["cases"], bucket):
            question = questions_by_id.get(case["case_id"], case.get("question", ""))
            lines.append(
                f"| `{case['case_id']}` | {question} | {case['observed_status']} | "
                f"{case['success_condition_met']} | {case['gold_hit']} | {case['graph_visits']} |"
            )
        lines.append("")

    lines.extend(
        [
            "## 5. Baseline-to-revised comparison (HW-11 shared cases)",
            "",
            "The expanded suite reuses the absent-fact and stopword controls from U0-HW-11. "
            "Full 8-case legacy packet remains under `evidence/evaluation/`.",
            "",
            "| Case | Baseline visits | Revised visits | Delta | Baseline status | Revised status |",
            "| --- | ---: | ---: | ---: | --- | --- |",
        ]
    )
    for row in summary.get("baseline_to_revised") or []:
        lines.append(
            f"| `{row['case_id']}` | {row['baseline_graph_visits']} | "
            f"{row['revised_graph_visits']} | {row['graph_visits_delta']} | "
            f"{row['baseline_status']} | {row['revised_status']} |"
        )
    lines.extend(
        [
            "",
            "Material efficiency gain: dragon-coronation style absent facts drop to 0 graph "
            "visits via `return_absent_query_concepts` while keeping correct `no_evidence`.",
            "",
            "## 6. Representative successful examples",
            "",
        ]
    )

    for record in example_success:
        pay = record["payload"]
        top = pay["results"][0]
        decisions = [round_row["decision"] for round_row in pay["rounds"]]
        excerpt = top["passage"][:220].replace("\n", " ")
        lines.extend(
            [
                f"### {record['case']['id']}",
                "",
                f"`{record['command']}`",
                "",
                f"- status=`{pay['status']}`; visits={pay['graph_visits']}; decisions=`{decisions}`",
                f"- Top citation: `{top['file']}`, line {top['line']}",
                f"- Passage excerpt: {excerpt}",
                "",
            ]
        )

    lines.extend(["## 7. Representative unsuccessful / limited examples", ""])
    for record in example_fail:
        pay = record["payload"]
        top = pay["results"][0]["file"] if pay["results"] else None
        decision = pay["rounds"][0]["decision"] if pay["rounds"] else "(none)"
        lines.extend(
            [
                f"### {record['case']['id']}",
                "",
                f"`{record['command']}`",
                "",
                f"- status=`{pay['status']}`; visits={pay['graph_visits']}; "
                f"decision=`{decision}`; top_file=`{top}`",
                f"- success_condition: {record['case'].get('success_condition')}",
                "",
            ]
        )

    hit_rate = by_bucket.get("expected_hit", {}).get("task_success_rate")
    fail_rate = by_bucket.get("expected_failure", {}).get("task_success_rate")
    obscure_rate = by_bucket.get("obscure_probe", {}).get("task_success_rate")
    lines.extend(
        [
            "## 8. Variation, failures, and limitations",
            "",
            f"n={metrics['case_count']} retained cases on one author vault (~739 notes). "
            "Conclusions do not generalize beyond this corpus, cold-rebuild maps, and "
            "compiled answers. Expected-hit misses (for example attunement) and expected-failure "
            "false leads (Moon Gate, Blind Moon Festival, Counterspell) show the agent can still "
            "retrieve related but wrong notes. Obscure probes are informational and should not be "
            "read as a deploy bar. Exact-term matching still misses paraphrases. Identity mode can "
            "spend the full eight-round budget. Corpus-wide concept scans raise cold-rebuild "
            "latency. `sample/` is gitignored; evaluators need the local vault to reproduce runs.",
            "",
            "## 9. Provisional recommendation evidence",
            "",
            f"**Deploy or use within a defined scope:** overall `task_success_rate={metrics['task_success_rate']}` "
            f"on the 40-case set"
            + (
                f" (hits={hit_rate}, correct-rejections={fail_rate}, obscure={obscure_rate})"
                if hit_rate is not None
                else ""
            )
            + f"; `median_elapsed_ms={metrics['median_elapsed_ms']}`; citations resolve to real "
            "vault paths on successful lookups. Scope would be author-supervised proper-name / "
            "rules citation lookup on this vault with human review.",
            "",
            "**Revise before use:** misleading leads remain on some absent/invented queries; "
            "attunement-style rules misses remain; obscure coverage is incomplete by design; "
            "HW-10 deploy bar is not fully measured. **Current provisional stance: revise before "
            "unsupervised use.**",
            "",
            "**Do not use for the intended purpose:** not indicated by these runs. No corpus "
            "mutation, credential exposure, or persistent wrong-answer lock-in was observed. "
            "Misleading leads exist but are inspectable via traces.",
            "",
            "## 10. Final-completion plan (before December 3)",
            "",
            "1. Keep the expanded 40-case suite as the frozen evaluation set for the final report.",
            "2. Reduce misleading distractors on Moon Gate / festival / Counterspell-style queries.",
            "3. Fix remaining expected-hit misses (attunement subject seeding).",
            "4. Cache corpus concept postings so absent-concept checks stay cheap.",
            "5. Write the final report and four-minute presentation from "
            "`evidence/evaluation-expanded/evaluation-summary.json`.",
            "",
            "Priority order follows evaluation evidence: misleading citations first, then "
            "remaining expected-hit gaps, then documentation/presentation.",
            "",
        ]
    )

    out = ROOT / "werner-daniel-project-evaluation.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
