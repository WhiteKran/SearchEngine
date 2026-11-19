"""Command-line entry point for the lore retrieval agent.

Run examples:
    python main.py "Where was the Phoenix Crown lost?" --rebuild
    python main.py "the the the" --map scratch.json --rebuild
"""

import argparse
import json
import os
from pathlib import Path

from lore.agent import run_agent


def main():
    """Parse CLI args, run one agent query, and print JSON or the answer only.

    Purpose:
        Thin command-line wrapper around run_agent. No ranking logic lives here.

    Pseudocode:
        parse question and flags (corpus, map, mode, model, rebuild, unweighted)
        try:
            payload = run_agent(...)
        except expected IO/value errors:
            exit with code 2 and error message
        if --answer-only:
            print answer text
        else:
            print full JSON payload
    """
    parser = argparse.ArgumentParser(
        description="Lexical lore retrieval with bounded graph exploration."
    )
    parser.add_argument(
        "question",
        nargs="?",
        default="",
        help="Natural-language lore question",
    )
    parser.add_argument("--corpus", type=Path, default=Path("sample"))
    parser.add_argument("--map", type=Path, default=Path("map.json"))
    parser.add_argument("--mode", choices=("auto", "lore", "rules"), default="auto")
    parser.add_argument(
        "--model",
        default=os.getenv("LORE_MODEL"),
        help="Installed local Ollama model",
    )
    parser.add_argument("--answer-only", action="store_true")
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--unweighted", action="store_true")
    args = parser.parse_args()
    try:
        payload = run_agent(
            args.question,
            corpus=args.corpus,
            map_path=args.map,
            rebuild=args.rebuild,
            weighted=not args.unweighted,
            mode=args.mode,
            model=args.model,
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, f"Error: {exc}\n")
    if args.answer_only:
        print(payload["answer"])
        return
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
