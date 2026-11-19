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
- `sample/` — full vault used for baseline runs

Requires Python 3.10+. Standard library only for the agent path. Optional local Ollama is isolated behind `--model`.

## Setup

```powershell
cd D:\Senior_Year\CS-4300\Final
python --version
```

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

## Baseline measurement

```powershell
python baseline/run_baseline.py
```

## Representative runs

```powershell
python main.py "Where was the Phoenix Crown lost?" --rebuild --map baseline/scratch-demo.json
python main.py "Where is the dragon coronation?" --rebuild --map baseline/scratch-demo.json
python main.py "the the the" --rebuild --map baseline/scratch-demo.json
```

Keep the map path outside the corpus. Do not commit `.env` files or credentials.
