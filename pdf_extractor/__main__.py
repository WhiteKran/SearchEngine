"""CLI: python -m pdf_extractor book.pdf --model <model>."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from pdf_extractor.agent import run_extractor


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Extract a PDF into a wikilinked Markdown vault via a tool-using agent."
    )
    parser.add_argument("pdf", type=Path, help="Path to the source PDF")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("extracted"),
        help="Parent output directory (final vault is <out>/<pdf_stem>)",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("OPENAI_MODEL") or os.getenv("LORE_MODEL"),
        help="Chat model id (or set OPENAI_MODEL)",
    )
    parser.add_argument(
        "--base-url",
        default=os.getenv("OPENAI_BASE_URL"),
        help="OpenAI-compatible API base URL",
    )
    parser.add_argument(
        "--api-key",
        default=os.getenv("OPENAI_API_KEY"),
        help="API key (optional for local servers)",
    )
    parser.add_argument(
        "--round-limit",
        type=int,
        default=80,
        help="Max agent rounds (default 80 for large PDFs)",
    )
    parser.add_argument(
        "--reader",
        choices=("pypdf", "ocr", "hybrid"),
        default="pypdf",
        help="Page text method: pypdf, ocr, or hybrid (OCR with pypdf fallback)",
    )
    parser.add_argument(
        "--dpi",
        type=int,
        default=200,
        help="Render DPI when --reader uses OCR (default 200)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=600,
        help="Seconds to wait for each model response (default 600)",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Delete prior Markdown/checkpoint in the vault before starting",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume from _checkpoint.json in the vault",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress live round/tool debug lines on stderr",
    )
    parser.add_argument(
        "--trace-only",
        action="store_true",
        help="Print full JSON payload instead of a short summary",
    )
    args = parser.parse_args(argv)
    if not args.model:
        parser.error("Provide --model or set OPENAI_MODEL")
    if not args.pdf.is_file():
        parser.error(f"PDF not found: {args.pdf.resolve()}")
    if args.clean and args.resume:
        parser.error("Use either --clean or --resume, not both")
    try:
        payload = run_extractor(
            args.pdf,
            model=args.model,
            out_parent=args.out,
            base_url=args.base_url,
            api_key=args.api_key,
            round_limit=args.round_limit,
            verbose=not args.quiet,
            reader=args.reader,
            dpi=args.dpi,
            timeout=args.timeout,
            clean=args.clean,
            resume=args.resume,
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    if args.trace_only:
        print(json.dumps(payload, indent=2))
    else:
        print(f"status: {payload['status']}")
        print(f"out_dir: {payload['out_dir']}")
        print(f"files: {len(payload['files'])}")
        if payload.get("summary"):
            print(f"summary: {payload['summary']}")
        for path in payload["files"]:
            print(f"  - {path}")
    return 0 if payload["status"] == "finished" else 1


if __name__ == "__main__":
    raise SystemExit(main())
