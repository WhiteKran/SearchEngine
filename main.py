"""Command-line entry point for the lore retrieval agent.

Run examples:
    python main.py "Where was the Phoenix Crown lost?" --rebuild
    python main.py --interactive --model qwen2.5:7b --map baseline/scratch-demo.json
    python main.py "Who is Angel?" -i --model qwen2.5:7b --answer-only
"""

import argparse
import json
import os
from pathlib import Path

from lore.agent import run_agent
from lore.corrections import (
    list_vault,
    rebuild_graph,
    resolve_note_path,
    write_note,
)
from lore.llm import (
    default_backend,
    default_model_name,
    default_timeout_seconds,
    llm_settings,
    set_llm_backend,
)


def load_dotenv(path: Path = Path(".env")) -> None:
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


def strip_sources(answer: str | None) -> str | None:
    """Remove trailing Sources: citation block from a composed answer."""
    if not answer:
        return answer
    marker = "\nSources:"
    if marker in answer:
        return answer.rsplit(marker, 1)[0].rstrip()
    if answer.startswith("Sources:"):
        return ""
    return answer


def print_payload(payload: dict, answer_only: bool, show_sources: bool = True) -> None:
    if answer_only:
        answer = payload.get("answer")
        if not show_sources:
            answer = strip_sources(answer)
        print(answer)
    else:
        view = dict(payload)
        if not show_sources and isinstance(view.get("answer"), str):
            view["answer"] = strip_sources(view["answer"])
        print(json.dumps(view, indent=2))
    print()


def ask_once(args, question: str, rebuild: bool, show_sources: bool = True) -> dict:
    payload = run_agent(
        question,
        corpus=args.corpus,
        map_path=args.map,
        rebuild=rebuild,
        weighted=not args.unweighted,
        mode=args.mode,
        model=args.model,
        llm_timeout=args.llm_timeout,
    )
    print_payload(payload, args.answer_only, show_sources=show_sources)
    return payload


def read_multiline(prompt: str) -> str:
    print(prompt)
    print("(Finish with a line containing only .)")
    lines = []
    while True:
        try:
            line = input()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if line.strip() == ".":
            break
        lines.append(line)
    return "\n".join(lines).strip()


def prompt_line(label: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    try:
        value = input(f"{label}{suffix}: ").strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return ""
    return value or default


def run_correction_mode(args, last_payload: dict | None) -> bool:
    """Guided flow: write/update a note, then rebuild the search graph.

    Returns True if the map was rebuilt (caller should rebuild on next query too
    only if needed; rebuild_graph already refreshed the map).
    """
    print()
    print("Correction mode — add or update a vault note, then rebuild the graph.")
    print("Paths are from the vault root (e.g. Rules/Attunement.md). Commands: cancel")
    suggestion = ""
    if last_payload and last_payload.get("results"):
        suggestion = last_payload["results"][0]["file"]
        print(f"Last top citation: {suggestion}")
    relative = prompt_line("note path (from vault root)", suggestion)
    if not relative or relative.lower() in {"cancel", "exit", "quit"}:
        print("Correction cancelled.\n")
        return False

    try:
        path = resolve_note_path(args.corpus, relative)
    except ValueError as exc:
        print(f"Error: {exc}\n")
        return False

    exists = path.is_file()
    rel = path.relative_to(args.corpus.resolve()).as_posix()
    print(f"Using vault-root path: {rel}")
    if exists:
        print(f"Existing note ({path.stat().st_size} bytes)")
        mode = prompt_line("mode: append or replace", "append").lower()
        if mode not in {"append", "replace"}:
            print("Correction cancelled.\n")
            return False
    else:
        print("Creating new note")
        mode = "replace"

    aliases: list[str] = []
    title = ""
    if mode == "replace":
        title = prompt_line("title", path.stem)
        alias_raw = prompt_line("aliases (comma-separated)", "")
        aliases = [part.strip() for part in alias_raw.split(",") if part.strip()]

    body = read_multiline("correction / note body")
    if not body:
        print("Correction cancelled (empty body).\n")
        return False

    link_raw = prompt_line("wikilinks to connect (comma-separated)", "")
    wikilinks = [part.strip() for part in link_raw.split(",") if part.strip()]

    confirm = prompt_line("write note and rebuild graph? (y/n)", "y").lower()
    if confirm not in {"y", "yes"}:
        print("Correction cancelled.\n")
        return False

    try:
        written = write_note(
            args.corpus,
            rel,
            body,
            title=title,
            aliases=aliases,
            wikilinks=wikilinks,
            mode=mode,
        )
        summary = rebuild_graph(args.corpus, args.map)
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}\n")
        return False

    print(f"Wrote {written.relative_to(args.corpus.resolve()).as_posix()}")
    print(
        f"Rebuilt graph: {summary['documents']} documents, "
        f"{summary['hyperlinks']} hyperlinks -> {summary['map_path']}"
    )
    print("Correction applied. Ask another question.\n")
    return True


def _print_llm_status(args) -> None:
    if not args.model:
        print(f"corpus={args.corpus}  map={args.map}  model=(compiled)")
        return
    settings = llm_settings()
    print(
        f"corpus={args.corpus}  map={args.map}  "
        f"backend={settings['backend']}  model={args.model}  via={settings['label']}"
    )


def print_shell_help(args, show_sources: bool) -> None:
    """Print interactive command help."""
    print(
        """
Commands
  /help                 Show this help
  exit | quit           Leave interactive mode
  /correct              Add/update a vault note and rebuild the graph
  /rebuild              Rebuild the search map from the corpus
  ls | /ls [path]       List folders and notes from the vault root
  /answer               Show answers only (default in -i)
  /json                 Show full JSON payloads
  /sources [on|off]     Toggle citation footer (default: hidden)
  /backend [openai|ollama]
                        Show or switch LLM backend
  /model [name]         Show or set the model name
  /compiled             Disable the LLM; use deterministic answers

Ask any other line as a lore/rules question.
""".strip()
    )
    print()
    _print_llm_status(args)
    print(f"Sources: {'shown' if show_sources else 'hidden'}")
    print()


def interactive_loop(args, first_question: str = "") -> None:
    """Answer questions repeatedly until the user exits."""
    print("Lore agent interactive mode. Type /help for commands.")
    _print_llm_status(args)
    print("Sources: hidden (toggle with /sources)")
    print()
    rebuild = args.rebuild
    answer_only = args.answer_only
    show_sources = False
    pending = first_question.strip()
    last_payload = None
    while True:
        if pending:
            question = pending
            pending = ""
        else:
            try:
                question = input("lore> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
        if not question:
            continue
        lowered = question.lower()
        if lowered in {"exit", "quit", "/exit", "/quit"}:
            break
        if lowered in {"help", "/help", "/?", "?"}:
            print_shell_help(args, show_sources)
            continue
        if lowered in {"/correct", "/correction"}:
            run_correction_mode(args, last_payload)
            rebuild = False
            continue
        if lowered == "ls" or lowered.startswith("ls ") or lowered.startswith("/ls"):
            parts = question.split(maxsplit=1)
            rel = parts[1].strip() if len(parts) > 1 else ""
            try:
                listing = list_vault(args.corpus, rel)
            except ValueError as exc:
                print(f"Error: {exc}\n")
                continue
            print(f"{listing['path']}/" if listing["path"] != "." else "./")
            for name in listing["folders"]:
                print(f"  {name}")
            for name in listing["notes"]:
                print(f"  {name}")
            if not listing["folders"] and not listing["notes"]:
                print("  (empty)")
            print()
            continue
        if lowered == "/rebuild":
            try:
                summary = rebuild_graph(args.corpus, args.map)
                print(
                    f"Rebuilt graph: {summary['documents']} documents, "
                    f"{summary['hyperlinks']} hyperlinks -> {summary['map_path']}\n"
                )
            except (OSError, ValueError) as exc:
                print(f"Error: {exc}\n")
            rebuild = False
            continue
        if lowered == "/json":
            answer_only = False
            print("Showing full JSON payloads.\n")
            continue
        if lowered == "/answer":
            answer_only = True
            print("Showing answers only.\n")
            continue
        if lowered.startswith("/sources"):
            parts = lowered.split()
            if len(parts) == 1:
                show_sources = not show_sources
            elif parts[1] in {"on", "show", "1", "true"}:
                show_sources = True
            elif parts[1] in {"off", "hide", "0", "false"}:
                show_sources = False
            else:
                print("Usage: /sources [on|off]\n")
                continue
            print(f"Sources: {'shown' if show_sources else 'hidden'}.\n")
            continue
        if lowered.startswith("/backend"):
            parts = question.split(maxsplit=1)
            if len(parts) == 1:
                print(
                    f"backend={default_backend()}  "
                    f"(use /backend openai | /backend ollama)\n"
                )
                continue
            try:
                chosen = set_llm_backend(parts[1].strip())
            except ValueError as exc:
                print(f"Error: {exc}\n")
                continue
            args.model = default_model_name(chosen)
            _print_llm_status(args)
            print()
            continue
        if lowered.startswith("/model"):
            parts = question.split(maxsplit=1)
            if len(parts) == 1:
                print(f"model={args.model or '(compiled)'}\n")
                continue
            args.model = parts[1].strip() or None
            _print_llm_status(args)
            print()
            continue
        if lowered == "/compiled":
            args.model = None
            print("Using compiled answers (no LLM).\n")
            continue
        try:
            previous = args.answer_only
            args.answer_only = answer_only
            last_payload = ask_once(
                args, question, rebuild=rebuild, show_sources=show_sources
            )
            args.answer_only = previous
        except (OSError, ValueError, KeyError, TypeError, TimeoutError) as exc:
            print(f"Error: {exc}\n")
        rebuild = False


def main():
    """Parse CLI args, run one query or an interactive session."""
    load_dotenv()
    parser = argparse.ArgumentParser(
        description="Lexical lore retrieval with bounded graph exploration."
    )
    parser.add_argument(
        "question",
        nargs="?",
        default="",
        help="Natural-language lore question (omit with -i for interactive mode)",
    )
    parser.add_argument("--corpus", type=Path, default=Path("sample"))
    parser.add_argument("--map", type=Path, default=Path("map.json"))
    parser.add_argument("--mode", choices=("auto", "lore", "rules"), default="auto")
    parser.add_argument(
        "--backend",
        choices=("openai", "ollama"),
        default=None,
        help="LLM backend: openai (.env OPENAI_*) or local ollama (default: auto)",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="LLM model name (default: OPENAI_MODEL or LORE_MODEL / OLLAMA_MODEL for that backend)",
    )
    parser.add_argument(
        "--llm-timeout",
        type=int,
        default=default_timeout_seconds(300),
        help="Seconds to wait for each LLM compose call (OPENAI_TIMEOUT_SECONDS / LORE_LLM_TIMEOUT)",
    )
    parser.add_argument(
        "--compiled",
        action="store_true",
        help="Force deterministic answers (ignore .env / --model)",
    )
    parser.add_argument(
        "-i",
        "--interactive",
        action="store_true",
        help="Keep prompting for questions after each answer",
    )
    parser.add_argument("--answer-only", action="store_true")
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--unweighted", action="store_true")
    args = parser.parse_args()
    if args.backend:
        try:
            set_llm_backend(args.backend)
        except ValueError as exc:
            parser.exit(2, f"Error: {exc}\n")
    if args.compiled:
        args.model = None
    elif args.model is None:
        args.model = default_model_name()

    if args.interactive or not args.question.strip():
        if not args.answer_only:
            args.answer_only = True
        try:
            interactive_loop(args, first_question=args.question)
        except (OSError, ValueError, KeyError, TypeError, TimeoutError) as exc:
            parser.exit(2, f"Error: {exc}\n")
        return

    try:
        ask_once(args, args.question, rebuild=args.rebuild)
    except (OSError, ValueError, KeyError, TypeError, TimeoutError) as exc:
        parser.exit(2, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
