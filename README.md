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
- `pdf_extractor/` — tool-using agent that turns a PDF into a wikilinked Markdown vault
- `tests/` — automated unit/integration tests plus manual scoring
- `fixtures/corpus/` — tiny linked corpus for repeatable tests
- `fixtures/pdfs/` — sample PDF for extractor tests
- `sample/` — full vault used for baseline runs
- `extracted/<pdf_stem>/` — default output of the PDF extractor

Requires Python 3.10+. Standard library only for the lore agent path. Optional local Ollama is isolated behind `--model`. The PDF extractor needs `pypdf` (`pip install -r requirements-extractor.txt`) and an OpenAI-compatible chat API.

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

## Baseline measurement (frozen U0-HW-11)

```powershell
python baseline/run_baseline.py
```

## Evaluation measurement (U0 evaluation / refinement)

Eight retained cases on `sample/`, weighted and unweighted, with baseline comparison:

```powershell
python baseline/run_evaluation.py
python baseline/make_evaluation_pdf.py
```

Retained JSON lives under `evidence/evaluation/`. The HW-11 slice under `evidence/vertical-slice/` is left unchanged for comparison.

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

## PDF extractor

Tool-using agent that reads a PDF **one page at a time**, decides relatedness against a ready buffer (`keep_related` / `archive_partial` / `archive_unrelated`), and writes notes under `extracted/<pdf_stem>/`. **Credits.md** and **Preface.md** stay at vault root and unconnected. Folders come from the **Contents** page via `suggest_folders_from_contents` → `register_contents`, including optional chapter page ranges (`toc_plan`). Archive tools default the Markdown body from the ready buffer when `body` is omitted. After a mid-page split, the leftover text stays ready for the next page. Chapter hubs live under TOC folders (e.g. `Races/Race.md`).

```powershell
pip install -r requirements-extractor.txt
python -m pdf_extractor fixtures/pdfs/sample_rules.pdf --model gpt-4o-mini
python -m pdf_extractor path\to\book.pdf --base-url http://127.0.0.1:11434/v1 --model qwen2.5 --reader pypdf
python -m pdf_extractor ".\Player's_Handbook.pdf" --base-url http://127.0.0.1:11434/v1 --model qwen2.5 --reader ocr
python main.py "What is a race?" --corpus extracted/sample_rules --map extracted-map.json --rebuild
```

`--reader pypdf` (default) uses embedded PDF text. `--reader ocr` renders each page and runs Tesseract. `--reader hybrid` prefers OCR but falls back to pypdf on garbled/cover pages. Use `--clean` to wipe prior Markdown in the vault, or `--resume` to continue from `_checkpoint.json`. Live debug lines print to stderr by default (`--quiet` to hide them). Each run overwrites `_extraction.json` and updates the checkpoint. Set `OPENAI_API_KEY` / `OPENAI_BASE_URL` / `OPENAI_MODEL` as needed.

Keep the map path outside the corpus. Do not commit `.env` files or credentials.
