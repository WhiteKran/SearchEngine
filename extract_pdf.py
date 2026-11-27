"""Thin CLI wrapper: python extract_pdf.py book.pdf --model <model>."""

from pdf_extractor.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
