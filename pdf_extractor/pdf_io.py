"""PDF page readers: embedded text (pypdf) or page-image OCR."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from pdf_extractor.vault_ops import choose_better_text, looks_garbled

READERS = ("pypdf", "ocr", "hybrid")


def reflow_ocr_data(data: dict) -> str:
    """Rebuild page text with wrapped lines joined and paragraph breaks kept.

    Uses Tesseract block/paragraph/line structure from image_to_data:
    - words on one line are spaced normally
    - lines inside the same paragraph are joined with spaces (reflow)
    - paragraph boundaries become blank lines
    """
    n = len(data.get("text") or [])
    line_words = defaultdict(list)
    line_top = {}
    line_height = {}
    for i in range(n):
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError, KeyError):
            continue
        if conf < 0:
            continue
        word = (data["text"][i] or "").strip()
        if not word:
            continue
        key = (
            int(data["block_num"][i]),
            int(data["par_num"][i]),
            int(data["line_num"][i]),
        )
        line_words[key].append(word)
        top = int(data["top"][i])
        height = int(data["height"][i])
        if key not in line_top or top < line_top[key]:
            line_top[key] = top
        line_height[key] = max(line_height.get(key, 0), height)

    if not line_words:
        return ""

    ordered = sorted(line_words, key=lambda key: (key[0], key[1], line_top[key], key[2]))
    paragraphs = []
    current_par = None
    current_lines = []
    prev_bottom = None

    for key in ordered:
        block, par, _line = key
        par_key = (block, par)
        line_text = " ".join(line_words[key])
        top = line_top[key]
        height = max(line_height[key], 1)
        # Extra-large vertical gap => force a paragraph break even if Tesseract
        # kept the same par_num (common with multi-column / spaced layouts).
        # Only treat unusually large gaps as paragraph breaks; normal wrapped
        # line spacing is typically near one line-height.
        gap_break = (
            prev_bottom is not None
            and current_par == par_key
            and (top - prev_bottom) > height * 2.2
        )
        if current_par is None:
            current_par = par_key
            current_lines = [line_text]
        elif par_key != current_par or gap_break:
            paragraphs.append(" ".join(current_lines))
            current_par = par_key
            current_lines = [line_text]
        else:
            current_lines.append(line_text)
        prev_bottom = top + height

    if current_lines:
        paragraphs.append(" ".join(current_lines))

    # Merge false paragraph breaks inside a sentence (common when OCR wraps lines).
    merged = []
    for para in paragraphs:
        if (
            merged
            and merged[-1]
            and merged[-1][-1] not in ".!?:;\"')"
            and para
            and para[0].islower()
        ):
            merged[-1] = f"{merged[-1]} {para}"
        else:
            merged.append(para)
    return "\n\n".join(merged).strip()


class PdfSource:
    """Uniform page-text access for the extractor tools."""

    def __init__(self, path: Path, method: str):
        self.path = Path(path).resolve()
        self.method = method
        self.page_count = 0

    def page_text(self, index: int) -> str:
        raise NotImplementedError


class PypdfSource(PdfSource):
    """Extract the PDF's embedded selectable text layer via pypdf."""

    def __init__(self, path: Path):
        super().__init__(path, "pypdf")
        from pypdf import PdfReader

        if not self.path.is_file():
            raise FileNotFoundError(f"PDF not found: {self.path}")
        self._reader = PdfReader(str(self.path))
        self.page_count = len(self._reader.pages)

    def page_text(self, index: int) -> str:
        if index < 0 or index >= self.page_count:
            raise IndexError(f"Page {index} out of range (0..{self.page_count - 1})")
        text = self._reader.pages[index].extract_text() or ""
        return text.strip()


class OcrSource(PdfSource):
    """Render each page to an image with PyMuPDF, then OCR with Tesseract."""

    def __init__(self, path: Path, dpi: int = 200):
        super().__init__(path, "ocr")
        if not self.path.is_file():
            raise FileNotFoundError(f"PDF not found: {self.path}")
        try:
            import pymupdf
        except ImportError as exc:
            raise ValueError(
                "OCR reader requires PyMuPDF. Install with: pip install pymupdf"
            ) from exc
        try:
            import pytesseract  # noqa: F401
            from PIL import Image  # noqa: F401
        except ImportError as exc:
            raise ValueError(
                "OCR reader requires pytesseract and Pillow. "
                "Install with: pip install pytesseract pillow"
            ) from exc
        self._pymupdf = pymupdf
        self._doc = pymupdf.open(str(self.path))
        self.page_count = self._doc.page_count
        self.dpi = max(72, int(dpi))
        self._cache = {}
        self._configure_tesseract(pytesseract)

    @staticmethod
    def _configure_tesseract(pytesseract):
        """Use PATH tesseract, or the usual Windows install location."""
        try:
            pytesseract.get_tesseract_version()
            return
        except pytesseract.TesseractNotFoundError:
            pass
        candidates = [
            Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
            Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
        ]
        for candidate in candidates:
            if candidate.is_file():
                pytesseract.pytesseract.tesseract_cmd = str(candidate)
                try:
                    pytesseract.get_tesseract_version()
                    return
                except pytesseract.TesseractNotFoundError:
                    continue
        raise ValueError(
            "Tesseract OCR is not installed or not on PATH. "
            "Install it from https://github.com/UB-Mannheim/tesseract/wiki "
            "and ensure `tesseract` works in a terminal."
        )

    def page_text(self, index: int) -> str:
        if index < 0 or index >= self.page_count:
            raise IndexError(f"Page {index} out of range (0..{self.page_count - 1})")
        if index in self._cache:
            return self._cache[index]
        import pytesseract
        from PIL import Image

        page = self._doc.load_page(index)
        zoom = self.dpi / 72.0
        matrix = self._pymupdf.Matrix(zoom, zoom)
        pixmap = page.get_pixmap(matrix=matrix, alpha=False)
        image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
        try:
            data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
            text = reflow_ocr_data(data)
            if not text:
                text = (pytesseract.image_to_string(image) or "").strip()
        except pytesseract.TesseractNotFoundError as exc:
            raise ValueError(
                "Tesseract OCR is not installed or not on PATH. "
                "Install it from https://github.com/tesseract-ocr/tesseract "
                "and ensure `tesseract` works in a terminal."
            ) from exc
        self._cache[index] = text
        return text


class HybridSource(PdfSource):
    """Prefer OCR spelling, fall back to pypdf when a page looks garbled."""

    def __init__(self, path: Path, dpi: int = 200):
        super().__init__(path, "hybrid")
        self._ocr = OcrSource(path, dpi=dpi)
        self._pypdf = PypdfSource(path)
        self.page_count = self._ocr.page_count
        self._cache = {}

    def page_text(self, index: int) -> str:
        if index < 0 or index >= self.page_count:
            raise IndexError(f"Page {index} out of range (0..{self.page_count - 1})")
        if index in self._cache:
            return self._cache[index]
        ocr_text = self._ocr.page_text(index)
        if not looks_garbled(ocr_text):
            self._cache[index] = ocr_text
            return ocr_text
        pypdf_text = self._pypdf.page_text(index)
        text, _which = choose_better_text(ocr_text, pypdf_text)
        self._cache[index] = text
        return text


def open_pdf(path, method: str = "pypdf", dpi: int = 200) -> PdfSource:
    """Open a PDF with the chosen reader (`pypdf`, `ocr`, or `hybrid`)."""
    chosen = (method or "pypdf").strip().lower()
    if chosen not in READERS:
        raise ValueError(f"Unknown PDF reader {method!r}. Choose one of: {', '.join(READERS)}")
    if chosen == "ocr":
        return OcrSource(path, dpi=dpi)
    if chosen == "hybrid":
        return HybridSource(path, dpi=dpi)
    return PypdfSource(path)


def page_text(source: PdfSource, index: int) -> str:
    """Return stripped text for a zero-based page index."""
    return source.page_text(index)


def page_preview(source: PdfSource, index: int, limit: int = 160) -> str:
    """Short single-line preview for debugging."""
    text = " ".join(page_text(source, index).split())
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"
