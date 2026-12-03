"""Build the accessible project-evaluation PDF. No secrets included."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from fpdf import FPDF

ROOT = Path(__file__).resolve().parents[1]
SUMMARY = json.loads(
    (ROOT / "evidence" / "evaluation" / "evaluation-summary.json").read_text(encoding="utf-8")
)
WEIGHTED = SUMMARY["weighted"]
BASELINE = json.loads(
    (ROOT / "evidence" / "vertical-slice" / "baseline-summary.json").read_text(encoding="utf-8")
)


def load_case(case_id: str) -> dict:
    path = ROOT / "evidence" / "evaluation" / f"weighted_{case_id}.json"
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


class PDF(FPDF):
    def footer(self) -> None:
        self.set_y(-15)
        self.set_font("Helvetica", size=9)
        self.cell(0, 10, f"Page {self.page_no()}", align="C")


def body(pdf: PDF, text: str, size: int = 11) -> None:
    pdf.set_font("Helvetica", size=size)
    pdf.multi_cell(0, 5, text)
    pdf.ln(1)


def heading(pdf: PDF, text: str) -> None:
    pdf.ln(2)
    pdf.set_font("Helvetica", style="B", size=13)
    pdf.multi_cell(0, 6, text)
    pdf.ln(1)


def main() -> None:
    commit, remote = git_info()
    out = ROOT / "werner-daniel-project-evaluation.pdf"
    metrics = WEIGHTED["metrics"]
    pdf = PDF()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()
    pdf.set_title("Werner Daniel Project Evaluation")
    pdf.set_author("Daniel Werner")

    pdf.set_font("Helvetica", style="B", size=16)
    pdf.multi_cell(0, 8, "Project Evaluation: Lore-file Retrieval Agent")
    pdf.ln(2)
    body(pdf, "Name: Daniel Werner")
    body(pdf, f"Repository URL: {remote}")
    body(pdf, f"Submitted commit: {commit}")
    body(pdf, "Course checkpoint: U0 agent evaluation and refinement.")

    heading(pdf, "1. Exact evaluation command")
    body(pdf, "Setup:")
    body(pdf, "  cd D:\\Senior_Year\\CS-4300\\Final")
    body(pdf, "  python --version   # requires Python 3.10+")
    body(pdf, "Tests:")
    body(pdf, "  python -m unittest discover -s tests -v")
    body(pdf, "Repeatable evaluation (writes evidence/evaluation/):")
    body(pdf, "  python baseline/run_evaluation.py")
    body(pdf, "Frozen U0-HW-11 baseline (preserved, not overwritten):")
    body(pdf, "  python baseline/run_baseline.py")
    body(pdf, "Rebuild this PDF after committing:")
    body(pdf, "  python baseline/make_evaluation_pdf.py")

    heading(pdf, "2. Implemented refinement")
    body(pdf, f"Motivated by U0-HW-11: {SUMMARY['refinement']['motivated_by']}")
    body(pdf, f"Change: {SUMMARY['refinement']['change']}")
    body(pdf, f"Expected effect: {SUMMARY['refinement']['expected_effect']}")
    body(
        pdf,
        "Comparable baseline preserved at evidence/vertical-slice/baseline-summary.json "
        f"(generated {BASELINE['generated_at_utc']}; success_rate="
        f"{BASELINE['metrics']['success_rate']}, mean_graph_visits="
        f"{BASELINE['metrics']['mean_graph_visits']}). "
        "Shared cases are compared under baseline_to_revised in evaluation-summary.json.",
    )

    heading(pdf, "3. Measure definitions")
    for name, spec in SUMMARY["measure_definitions"].items():
        body(pdf, f"- {name}: {spec['definition']} Direction: {spec['direction']}.")

    heading(pdf, "4. Result table (weighted / revised)")
    body(
        pdf,
        f"Aggregates on {metrics['case_count']} retained cases: "
        f"task_success_rate={metrics['task_success_rate']}; "
        f"gold_hit_rate={metrics['gold_hit_rate']}; "
        f"median_elapsed_ms={metrics['median_elapsed_ms']}; "
        f"p95_elapsed_ms={metrics['p95_elapsed_ms']}; "
        f"mean_graph_visits={metrics['mean_graph_visits']}.",
    )
    for case in WEIGHTED["cases"]:
        decisions = ", ".join(case["terminal_decisions"]) or "(none)"
        body(
            pdf,
            f"- {case['case_id']}: kind={case['kind']}; status={case['observed_status']}; "
            f"success={case['success_condition_met']}; gold_hit={case['gold_hit']}; "
            f"elapsed_ms={case['elapsed_ms']}; visits={case['graph_visits']}; "
            f"decisions={decisions}",
        )

    heading(pdf, "5. Baseline-to-revised comparison")
    body(
        pdf,
        "Unweighted rerun (same eight cases) yields task_success_rate="
        f"{SUMMARY['unweighted']['metrics']['task_success_rate']} and mean_graph_visits="
        f"{SUMMARY['unweighted']['metrics']['mean_graph_visits']}, so visit-history weighting "
        "did not change task outcomes on this set.",
    )
    for row in SUMMARY["baseline_to_revised"]:
        body(
            pdf,
            f"- {row['case_id']}: visits {row['baseline_graph_visits']} -> "
            f"{row['revised_graph_visits']} (delta {row['graph_visits_delta']}); "
            f"status {row['baseline_status']} -> {row['revised_status']}; "
            f"success {row['baseline_success']} -> {row['revised_success']}",
        )
    body(
        pdf,
        "Material efficiency gain: unsuccessful_dragon_coronation dropped from 3 distractor "
        "graph visits to 0 via return_absent_query_concepts (coronation has zero vault hits) "
        "while keeping correct no_evidence.",
    )

    heading(pdf, "6. Representative successful examples")
    phoenix = load_case("supported_phoenix_crown")
    madness = load_case("supported_dragon_madness")
    for label, record in (
        ("Supported ordinary lookup", phoenix),
        ("Supported disease definition", madness),
    ):
        pay = record["payload"]
        top = pay["results"][0]
        body(pdf, f"{label}: {record['command']}")
        body(
            pdf,
            f"status={pay['status']}; visits={pay['graph_visits']}; "
            f"decisions={[r['decision'] for r in pay['rounds']]}",
        )
        body(pdf, f"Top citation: {top['file']}, line {top['line']}")
        body(pdf, f"Passage excerpt: {top['passage'][:220]}")

    heading(pdf, "7. Representative unsuccessful / limited examples")
    coronation = load_case("unsuccessful_dragon_coronation")
    moon = load_case("limited_moon_gate_sample")
    body(pdf, f"Absent-fact (correct rejection): {coronation['command']}")
    body(
        pdf,
        f"status={coronation['payload']['status']}; visits={coronation['payload']['graph_visits']}; "
        f"decision={coronation['payload']['rounds'][0]['decision']}",
    )
    absent = coronation["payload"]["rounds"][0].get("absent_concepts")
    body(
        pdf,
        "Execution evidence: corpus scan found absent query concepts "
        f"{absent}; the agent returned no_evidence with zero graph visits instead of "
        "citing the Dragons subject page.",
    )
    body(pdf, f"Misleading / unsupported in sample vault: {moon['command']}")
    body(
        pdf,
        f"status={moon['payload']['status']}; success_condition_met=False; "
        f"top_file={moon['payload']['results'][0]['file'] if moon['payload']['results'] else None}",
    )
    body(
        pdf,
        "Execution evidence: lexical overlap retrieved extradimensional-item notes instead of a "
        "Moon Gate opening mechanism. This is a known false-lead failure mode.",
    )

    heading(pdf, "8. Variation, failures, and limitations")
    body(
        pdf,
        "n=8 retained cases on one author vault (~676 notes). Conclusions do not generalize "
        "beyond this corpus, cold-rebuild maps, and compiled answers. Exact-term matching still "
        "misses paraphrases. Identity mode can spend the full eight-round budget. Lines with "
        "Markdown links remain non-searchable passages. The PDF extractor path is implemented "
        "but not yet part of this lore-agent evaluation set. sample/ is gitignored; evaluators "
        "need the local vault to reproduce baseline/run_evaluation.py.",
    )

    heading(pdf, "9. Provisional recommendation evidence")
    body(
        pdf,
        f"Deploy or use within a defined scope: task_success_rate={metrics['task_success_rate']} "
        f"and gold_hit_rate={metrics['gold_hit_rate']} on this eight-case set; "
        f"median_elapsed_ms={metrics['median_elapsed_ms']}; citations resolve to real vault "
        "paths; correct no_evidence on the absent-fact and stopword cases. Scope would be "
        "author-supervised proper-name / rules citation lookup on this vault with human review.",
    )
    body(
        pdf,
        "Revise before use: the Moon Gate case shows misleading partial_support citations; "
        "corpus-wide concept scans raise cold-rebuild latency; no frozen 12-question held-out "
        "set yet; paraphrase and ambiguity handling remain weak; HW-10 deploy bar (held-out "
        "top-1 and correct no-evidence each >=80% with warm-history checks) is not fully "
        "measured. Current provisional stance: revise before unsupervised use.",
    )
    body(
        pdf,
        "Do not use for the intended purpose: not indicated by these runs. No corpus mutation, "
        "credential exposure, or persistent wrong-answer lock-in was observed. Misleading leads "
        "exist but are inspectable via traces.",
    )

    heading(pdf, "10. Final-completion plan (before December 3)")
    body(
        pdf,
        "1) Freeze a labeled 12-question set (direct, linked, paraphrase, ambiguous, absent). "
        "2) Reduce misleading distractors on Moon Gate-style queries (phrase gating / ambiguity). "
        "3) Cache corpus concept postings so absent-concept checks stay cheap. "
        "4) Write the final report and four-minute presentation from evaluation-summary.json. "
        "5) Document how reviewers obtain sample/ or a redacted subset. "
        "Priority order follows evaluation evidence: misleading citations first, then latency/"
        "coverage of the frozen set, then documentation/presentation.",
    )

    pdf.output(out)
    pdfs_dir = ROOT / "pdfs"
    pdfs_dir.mkdir(exist_ok=True)
    shutil.copy2(out, pdfs_dir / out.name)
    print(out)
    print(pdfs_dir / out.name)


if __name__ == "__main__":
    main()
