# Lore-file retrieval agent

Deterministic lexical retrieval with bounded graph exploration over a local Markdown vault.

## Layout

- `main.py` — CLI entry point only
- `lore/` — agent package
  - `terms.py` — query/passage tokenization
  - `planner.py` — search plan and explore loop
  - `explorer.py` — corpus index, graph, map I/O
  - `composer.py` — cited answers (optional local Ollama)
  - `agent.py` — `run_agent()` wiring and inspectable state
- `tests/` — automated unit/integration tests plus manual scoring
- `fixtures/corpus/` — tiny linked corpus for repeatable tests
- `fixtures/pdfs/` — sample PDF for extractor tests
- `sample/` — full vault used for baseline runs
- `extracted/<pdf_stem>/` — default output of the PDF extractor

## Automated tests

```powershell
python -m unittest discover -s tests -v
```

## Manual quality scoring

Rates correctness, accuracy, and depth (how much useful evidence was retrieved):

```powershell
python tests/score_manual.py
python tests/score_manual.py --question "Where was the Phoenix Crown lost?"
```

Scores append to `evidence/manual-scores.jsonl`.

## Baseline measurement (frozen U0-HW-11)

```powershell
python baseline/run_baseline.py
```

## Evaluation measurement (U0 evaluation / refinement)

Eight retained cases on `sample/`, weighted and unweighted, with baseline comparison:

```powershell
python baseline/run_evaluation.py
python baseline/make_evaluation_md.py
```

Expanded 40-case criteria (10 expected hits, 10 expected failures, 20 obscure probes):

```powershell
python baseline/run_evaluation.py --cases baseline/evaluation_cases_expanded.json --out evidence/evaluation-expanded --weighted-only
python baseline/run_evaluation.py --cases baseline/evaluation_cases_expanded.json --out evidence/evaluation-expanded --weighted-only --model qwen2.5:7b
```

Default evaluation is compiled (no LLM). Pass `--model`, `--backend`, or `--use-env-model` to compose answers like `main.py`.

Case catalog: `baseline/evaluation_cases_expanded.md`. Retained JSON lives under `evidence/evaluation/` (HW-12) or `evidence/evaluation-expanded/`. The HW-11 slice under `evidence/vertical-slice/` is left unchanged. The polished Markdown report is `werner-daniel-project-evaluation.md`. `baseline/make_evaluation_md.py` refreshes live metrics in that report from `evidence/evaluation-expanded/` and syncs `werner-daniel-project-evaluation.generated.md`.

Final submission PDF (rubric deliverable):

```powershell
python baseline/make_final_pdf.py
```

Writes `werner-daniel-final-agent-project.pdf` from live evaluation metrics plus [werner-daniel-final-agent-project.md](werner-daniel-final-agent-project.md).

## Live vault-graph exploration

Watch the agent walk the note graph in real time:

```powershell
python vault_graph.py vault-map.json --serve --corpus sample
python vault_graph.py vault-map.json --serve --corpus sample --model qwen2.5:7b
python vault_graph.py vault-map.json --serve --corpus sample --backend openai --model gpt-4o-mini
```

Open the shown URL, type a question, click **Trace**. Visited notes, frontier targets, and path edges update as each planner round finishes. Check **Use LLM** (and set the model) to compose the answer the same way as `main.py`; leave it off for compiled answers only. Use `--step-delay 0.7` to slow the animation, or `--compiled` to default the UI to non-LLM mode.

Static HTML export (no live tracing):

```powershell
python vault_graph.py vault-map.json
```

## Representative runs

```powershell
python main.py "Where was the Phoenix Crown lost?" --rebuild --map baseline/scratch-demo.json
python main.py "Where is the dragon coronation?" --rebuild --map baseline/scratch-demo.json
python main.py "the the the" --rebuild --map baseline/scratch-demo.json
```

## Interactive session

Keep asking questions in one process (`exit` or `quit` to stop). The map rebuilds only on the first turn when `--rebuild` is set:

```powershell
python main.py -i --rebuild --map baseline/scratch-demo.json --model qwen2.5:7b
python main.py "Who is Angel?" -i --map baseline/scratch-demo.json --model qwen2.5:7b
```

In-session commands: `exit`, `quit`, `/correct`, `/rebuild`, `/json`, `/answer`.

### Live corrections

After a wrong answer, type `/correct` to add or update a Markdown note (new node or append), optionally add `[[wikilinks]]`, then rebuild the search graph immediately:

```text
lore> /correct
note path: Locations/.../Cities/Belvenia.md
mode: append
correction / note body
...
.
wikilinks to connect: Eiser
write note and rebuild graph? (y/n) [y]: y
```

`/rebuild` rescans the vault and rewrites the map without editing a note.
