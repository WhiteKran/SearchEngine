"""Build the accessible vertical-slice PDF. No secrets included."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from fpdf import FPDF

ROOT = Path(__file__).resolve().parents[1]
SUMMARY = json.loads(
    (ROOT / "evidence" / "vertical-slice" / "baseline-summary.json").read_text(encoding="utf-8")
)
SUPPORTED = json.loads(
    (ROOT / "evidence" / "vertical-slice" / "supported_phoenix_crown.json").read_text(encoding="utf-8")
)


def git_info() -> tuple[str, str]:
    """Return (commit_sha, public_https_repo_url)."""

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
    if not commit or not all(ch in "0123456789abcdef" for ch in commit.lower()) or len(commit) < 7:
        commit = "NO_COMMIT_YET"
    remote = run(["remote", "get-url", "origin"]) or "LOCAL_ONLY_NO_REMOTE"
    # Prefer a browsable HTTPS URL in the PDF (no credentials).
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
    out = ROOT / "werner-daniel-vertical-slice.pdf"
    pdf = PDF()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()
    pdf.set_title("Werner Daniel Vertical Slice")
    pdf.set_author("Daniel Werner")

    pdf.set_font("Helvetica", style="B", size=16)
    pdf.multi_cell(0, 8, "Vertical Slice: Lore-file Retrieval Agent")
    pdf.ln(2)
    body(pdf, "Name: Daniel Werner")
    body(pdf, f"Repository URL: {remote}")
    body(pdf, f"Submitted commit: {commit}")
    body(pdf, "Course checkpoint: U0 vertical slice (baseline for Nov 19 refinement).")

    heading(pdf, "1. Exact commands")
    body(pdf, "Setup:")
    body(pdf, "  cd D:\\Senior_Year\\CS-4300\\Final")
    body(pdf, "  python --version   # requires Python 3.10+")
    body(pdf, "Tests (fixture corpus; no network / no Ollama):")
    body(pdf, "  python -m unittest discover -s tests -v")
    body(pdf, "Baseline measurement and retained evidence:")
    body(pdf, "  python baseline/run_baseline.py")
    body(pdf, "Manual scoring (optional quality ratings):")
    body(pdf, "  python tests/score_manual.py")
    body(pdf, "Equivalent single-case commands used by the baseline runner:")
    for case in SUMMARY["cases"]:
        body(pdf, f"  {case['command']}")

    heading(pdf, "2. Implemented agent-environment path")
    body(
        pdf,
        "Path: natural-language question -> Planner.plan (term extraction, mode) -> "
        "Explorer indexes Markdown + hyperlink/wikilink graph and ranks seeds by distinct "
        "query-term overlap (plus optional visit/neighbor/folder bonus) -> Planner.run issues "
        "bounded search rounds, follows wiki/neighbor/seed frontiers, records decisions -> "
        "Explorer.record_visits + save map -> AnswerComposer returns cited passages "
        "(compiled mode for this slice; optional local Ollama is isolated behind --model).",
    )
    body(
        pdf,
        "Inspectability: each run emits plan, rounds (searched files, passages, best overlap, "
        "decision, next_files, available_actions), inspected files, results, elapsed_ms, "
        "graph_visits, and an inspection block with percepts, relevant state, and environment effects.",
    )
    body(
        pdf,
        "Failure handling: stopword-only / empty queries terminate as unsupported; absent facts "
        "terminate as no_evidence with an explicit message; map/corpus mismatches raise errors "
        "without modifying the corpus.",
    )

    heading(pdf, "3. Changes from U0-HW-10")
    body(
        pdf,
        "Material changes retained and justified: (1) production corpus expanded from the "
        "three-file PoC to the author vault under sample/ (~676 notes) so graph/history effects "
        "can be measured; (2) Obsidian wikilink parsing added because the vault uses [[Note]] "
        "links; (3) identity and rules lookup modes added for who-is and mechanics questions; "
        "(4) optional Ollama composition remains off by default and is excluded from tests/"
        "baseline so repository checks stay deterministic; (5) run_agent() + inspection envelope "
        "added for the vertical-slice reviewability requirement; (6) code split into main.py and "
        "the lore/ package with separate automated tests. Ranking rule, three-round lore "
        "budget, visit bonus cap, and map-outside-corpus rule match HW-10.",
    )

    heading(pdf, "4. Baseline result table")
    body(
        pdf,
        "Numerical measures: wall-clock elapsed_ms and graph_visits per query "
        f"(median elapsed_ms={SUMMARY['metrics']['median_elapsed_ms']}, "
        f"mean graph_visits={SUMMARY['metrics']['mean_graph_visits']}, "
        f"case success_rate={SUMMARY['metrics']['success_rate']}).",
    )
    for case in SUMMARY["cases"]:
        decisions = ", ".join(case["terminal_decisions"]) or "(none)"
        body(
            pdf,
            f"- {case['case_id'].replace('_', ' ')}: status={case['observed_status']}; "
            f"success_condition_met={case['success_condition_met']}; "
            f"elapsed_ms={case['elapsed_ms']}; graph_visits={case['graph_visits']}; "
            f"decisions={decisions}",
        )

    heading(pdf, "5. Selected execution evidence")
    pay = SUPPORTED["payload"]
    body(pdf, f"Supported case command: {SUPPORTED['command']}")
    body(pdf, f"Terminal status: {pay['status']}; answer_mode={pay['answer_mode']}")
    body(pdf, f"Rounds/decisions: {[r['decision'] for r in pay['rounds']]}")
    body(pdf, f"Searched: {[r['searched'] for r in pay['rounds']]}")
    top = pay["results"][0]
    body(pdf, f"Top citation: {top['file']}, line {top['line']}")
    body(pdf, f"Passage excerpt: {top['passage'][:220]}")
    body(pdf, f"Inspection terminal_condition: {pay['inspection']['terminal_condition']}")
    body(pdf, "Raw retained files: evidence/vertical-slice/*.json and baseline-summary.json")

    heading(pdf, "6. Omissions and known failures")
    body(
        pdf,
        "No frozen 12-question evaluation set yet. Partial-support is not labeled separately "
        "from found. Exact-term matching still misses paraphrases. Lines containing Markdown "
        "links are skipped as searchable passages (HW-10 limitation). Optional LLM answers are "
        "not part of the baseline. The local sample/ vault is gitignored due to size; fixtures/"
        "corpus supports offline tests. Large vault maps are not copied into evidence.",
    )

    heading(pdf, "7. Evidence-based change for next checkpoint")
    body(pdf, SUMMARY["design_change_supported_by_results"])

    pdf.output(out)
    pdfs_dir = ROOT / "pdfs"
    pdfs_dir.mkdir(exist_ok=True)
    shutil.copy2(out, pdfs_dir / out.name)
    print(out)
    print(pdfs_dir / out.name)


if __name__ == "__main__":
    main()
