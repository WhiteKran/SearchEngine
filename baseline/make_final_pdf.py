"""Build a single-page werner-daniel-final-agent-project.pdf."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from fpdf import FPDF

ROOT = Path(__file__).resolve().parents[1]
SUMMARY_PATH = ROOT / "evidence" / "evaluation-expanded" / "evaluation-summary.json"
OUT = ROOT / "werner-daniel-final-agent-project.pdf"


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

    commit = run(["rev-parse", "HEAD"]) or "NO_COMMIT_YET"
    dirty = run(["status", "--porcelain"])
    if dirty:
        commit = f"{commit} (dirty; commit before submit)"
    remote = run(["remote", "get-url", "origin"]) or "LOCAL_ONLY_NO_REMOTE"
    ssh = re.match(r"git@([^:]+):(.+?)(?:\.git)?$", remote)
    if ssh:
        remote = f"https://{ssh.group(1)}/{ssh.group(2)}"
    elif remote.endswith(".git"):
        remote = remote[:-4]
    return commit, remote


class PDF(FPDF):
    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Helvetica", size=8)
        self.cell(0, 8, f"Page {self.page_no()}", align="C")


def body(pdf: PDF, text: str, size: int = 9) -> None:
    pdf.set_font("Helvetica", size=size)
    pdf.multi_cell(0, 3.6, text)
    pdf.ln(0.4)


def heading(pdf: PDF, text: str) -> None:
    pdf.ln(0.8)
    pdf.set_font("Helvetica", style="B", size=10)
    pdf.multi_cell(0, 4, text)
    pdf.ln(0.3)


def mono(pdf: PDF, text: str) -> None:
    pdf.set_font("Courier", size=7.5)
    pdf.multi_cell(0, 3.2, text)
    pdf.ln(0.4)


def main() -> None:
    commit, remote = git_info()
    summary = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    metrics = summary["weighted"]["metrics"]
    by_bucket = metrics.get("by_bucket") or {}
    hit = by_bucket.get("expected_hit", {}).get("task_success_rate")
    fail = by_bucket.get("expected_failure", {}).get("task_success_rate")
    obscure = by_bucket.get("obscure_probe", {}).get("task_success_rate")

    phoenix = json.loads(
        (ROOT / "evidence/evaluation-expanded/weighted_hit_phoenix_crown.json").read_text(
            encoding="utf-8"
        )
    )
    moon = json.loads(
        (ROOT / "evidence/evaluation-expanded/weighted_fail_moon_gate.json").read_text(
            encoding="utf-8"
        )
    )

    pdf = PDF(format="letter")
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.set_margins(12, 10, 12)
    pdf.add_page()
    pdf.set_title("Werner Daniel Final Agent Project")
    pdf.set_author("Daniel Werner")

    pdf.set_font("Helvetica", style="B", size=12)
    pdf.multi_cell(0, 5, "Final Agent Project: Lore-File Retrieval Agent")
    pdf.ln(0.5)
    body(
        pdf,
        f"Daniel Werner | {remote} | commit {commit}",
    )

    heading(pdf, "1. Problem, PEAS, and strategy")
    body(
        pdf,
        "Users: campaign organizers/players. Task: cited retrieval of lore/rules from a local "
        "Obsidian Markdown vault; organizer remains canon authority. Environment: vault + JSON "
        "map outside vault; CLI main.py (+ optional vault_graph --serve). Performance: retrieval "
        "success, correct rejection, latency, visits. Actuators: bounded search, follow links, "
        "compile/LLM compose, map save. Sensors: question, paths, passages, wiki/MD links, folders, visits.",
    )
    body(
        pdf,
        "Strategy: heuristic graph search with feedback loop (LLM optional after retrieval). "
        "Architecture:",
    )
    mono(
        pdf,
        "Q [--mode][--model] -> plan(terms, flags identity|rules|catalog|count, round_limit 3|8)\n"
        "-> Explorer index/rank (vault read-only; map stores edges/visits)\n"
        "-> early unsupported|absent|catalog  OR  loop: search->evaluate->\n"
        "     continue follow_wikilink|search_neighbors|search_next_seed\n"
        "     stop full_match|rules_subject|exhausted|round_limit\n"
        "-> save map -> status unsupported|no_evidence|partial_support|found\n"
        "-> compiled cites (or LLM if --model) + rounds/inspection",
    )

    heading(pdf, "2. Commands, tests, and evaluation")
    mono(
        pdf,
        "python -m unittest discover -s tests -v\n"
        "python baseline/run_evaluation.py --cases baseline/evaluation_cases_expanded.json "
        "--out evidence/evaluation-expanded --weighted-only\n"
        "python baseline/run_baseline.py\n"
        "python baseline/make_final_pdf.py\n"
        "python main.py \"Where was the Phoenix Crown lost?\" --corpus sample "
        "--map baseline/scratch-demo.json --rebuild --compiled\n"
        "python main.py -i --rebuild --map vault-map.json --corpus sample --compiled\n"
        "python vault_graph.py vault-map.json --serve --corpus sample",
    )
    body(
        pdf,
        "Interactive lore>: /help /correct /rebuild /json /answer /sources /backend /model /compiled. "
        "Python 3.10+; sample/ gitignored; no secrets in repo.",
    )

    heading(pdf, "3. Numerical results (compiled, n=40)")
    body(
        pdf,
        f"task_success_rate={metrics['task_success_rate']}; gold_hit_rate={metrics['gold_hit_rate']}; "
        f"hits={hit}; expected_failures={fail}; obscure={obscure}; "
        f"median_elapsed_ms={metrics['median_elapsed_ms']}; p95={metrics['p95_elapsed_ms']}; "
        f"mean_visits={metrics['mean_graph_visits']}; max_visits={metrics['max_graph_visits']}. "
        f"Summary: evidence/evaluation-expanded/ ({summary.get('generated_at_utc')}). "
        "HW-11 control: coronation visits 3->0 via return_absent_query_concepts. "
        "HW-10 bar: >=80% overall met as retrieval success; rejection 70% misses >=80%; "
        "compiled median <1s met; citation/answer-fact quality only partially measured.",
    )

    heading(pdf, "4. Representative examples")
    pay = phoenix["payload"]
    top = pay["results"][0]["file"] if pay["results"] else None
    mpay = moon["payload"]
    mtop = mpay["results"][0]["file"] if mpay["results"] else None
    body(
        pdf,
        f"Success Phoenix Crown: status={pay['status']}, visits={pay['graph_visits']}, "
        f"decisions={[r['decision'] for r in pay['rounds']]}, top={top}. "
        "Absent-fact coronation: no_evidence, 0 visits. "
        f"Fail Moon Gate: status={mpay['status']}, visits={mpay['graph_visits']}, top={mtop} "
        "(misleading related note). Invented Blind Moon Festival wrongly found. "
        "Stopwords -> unsupported. Raw: evidence/evaluation-expanded/weighted_*.json",
    )

    heading(pdf, "5. Limitations and recommendation: REVISE")
    body(
        pdf,
        "Limits: retrieval rubric weaker than HW-10 answer-quality; misleading leads; "
        "paraphrase misses; absence checks can false-reject; LLM quality unscored; cold concept-scan cost. "
        "REVISE before unsupervised use. Scope: author-supervised lookup with human citation review. "
        "Action: cut misleading leads, improve paraphrase handling, re-check HW-10 thresholds. "
        "Evidence supports supervised usefulness without claiming unsupervised deploy readiness.",
    )

    pdf.output(str(OUT))
    pages = pdf.page_no()
    print(OUT)
    print(f"pages={pages}")
    if pages != 1:
        raise SystemExit(f"Expected 1 page, got {pages}")


if __name__ == "__main__":
    main()
