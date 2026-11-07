# Lore-file retrieval agent

Deterministic lexical retrieval with bounded graph exploration over a local Markdown vault. Design: `HW-10.md`. Vertical-slice report: `werner-daniel-vertical-slice.pdf`.

Requires Python 3.10+. Standard library only for the agent path. Optional local Ollama answer composition is isolated behind `--model` and is not used by tests or the baseline runner.

## Setup

```powershell
cd D:\Senior_Year\CS-4300\Final
python --version
```

## Automated tests (fixture corpus, no network)

```powershell
python -m unittest test_lore.py -v
```

## Vertical-slice baseline (three retained cases on `sample/`)

```powershell
python baseline/run_baseline.py
```

Evidence is written under `evidence/vertical-slice/`:

- `supported_phoenix_crown.json`
- `unsuccessful_dragon_coronation.json`
- `unsupported_stopwords.json`
- `baseline-summary.json`

## Representative single runs

```powershell
python lore.py "Where was the Phoenix Crown lost?" --rebuild --map baseline/scratch-demo.json
python lore.py "Where is the dragon coronation?" --rebuild --map baseline/scratch-demo.json
python lore.py "the the the" --rebuild --map baseline/scratch-demo.json
```

Each JSON result includes the plan, search rounds, decisions, inspected files, citations, elapsed milliseconds, graph visits, and an `inspection` block covering percepts, available actions, relevant state, and environment effects.

Keep the map path outside the corpus. Use `--unweighted` with a separate map to disable visit/neighbor ranking bonuses. Use `--rebuild` to reset visit history. Do not commit `.env` files or credentials.
