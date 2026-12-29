"""PyMuPDF primary PDF extractor with word/block coordinates and table reconstruction."""

import io
import time
from collections import defaultdict
from dataclasses import dataclass, field

import pymupdf as fitz


@dataclass(frozen=True)
class PyMuPdfPageOutput:
    """Raw PyMuPDF extraction output for a single page."""

    page_number: int
    raw_text: str
    words: list[dict]
    blocks: list[dict]
    tables: list[list[list[str]]]
    processing_ms: float
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class PyMuPdfDocumentOutput:
    """Raw PyMuPDF extraction output for an entire PDF."""

    success: bool
    pages: list[PyMuPdfPageOutput]
    combined_text: str
    total_ms: float
    error_code: str | None = None
    error_message: str | None = None


def _reconstruct_tables_from_words(
    words: list[tuple],
    *,
    y_tolerance: float = 4.0,
    min_cols: int = 4,
    min_rows: int = 2,
) -> list[list[list[str]]]:
    """Reconstruct table-like rows using PyMuPDF word bounding-box coordinates."""
    if not words:
        return []

    # Group words into horizontal lines by y0 coordinate
    sorted_words = sorted(words, key=lambda w: (round(w[1] / y_tolerance), w[0]))
    lines: list[list[tuple]] = []
    for w in sorted_words:
        if not lines or abs(w[1] - lines[-1][0][1]) > y_tolerance:
            lines.append([w])
        else:
            lines[-1].append(w)

    # Split each line into cells separated by horizontal gaps > 12pt
    candidate_rows: list[list[str]] = []
    for line in lines:
        line_sorted = sorted(line, key=lambda w: w[0])
        cells: list[str] = []
        current_tokens: list[str] = [line_sorted[0][4]]
        prev_x1 = line_sorted[0][2]
        for w in line_sorted[1:]:
            gap = w[0] - prev_x1
            if gap > 12.0:
                cells.append(" ".join(current_tokens).strip())
                current_tokens = [w[4]]
            else:
                current_tokens.append(w[4])
            prev_x1 = w[2]
        cells.append(" ".join(current_tokens).strip())
        if len(cells) >= min_cols:
            candidate_rows.append(cells)

    if len(candidate_rows) < min_rows:
        return []
    return [candidate_rows]


def extract_with_pymupdf(content: bytes) -> PyMuPdfDocumentOutput:
    """Extract embedded text, word/block bounding boxes, and tables using PyMuPDF."""
    t_start = time.perf_counter()
    try:
        doc = fitz.open(stream=content, filetype="pdf")
    except Exception as exc:
        return PyMuPdfDocumentOutput(
            success=False,
            pages=[],
            combined_text="",
            total_ms=round((time.perf_counter() - t_start) * 1000, 2),
            error_code="ERR_CORRUPT_FILE",
            error_message=f"Could not open PDF with PyMuPDF: {type(exc).__name__}",
        )

    try:
        pages_out: list[PyMuPdfPageOutput] = []
        text_parts: list[str] = []

        for idx, page in enumerate(doc):
            tp0 = time.perf_counter()
            warnings: list[str] = []
            raw_text = (page.get_text("text") or "").strip()
            raw_words = page.get_text("words") or []
            raw_blocks = page.get_text("blocks") or []

            words_dicts = [
                {
                    "text": w[4],
                    "bbox": [round(float(w[0]), 2), round(float(w[1]), 2), round(float(w[2]), 2), round(float(w[3]), 2)],
                    "block_no": int(w[5]),
                    "line_no": int(w[6]),
                }
                for w in raw_words
            ]
            blocks_dicts = [
                {
                    "bbox": [round(float(b[0]), 2), round(float(b[1]), 2), round(float(b[2]), 2), round(float(b[3]), 2)],
                    "text": str(b[4]).strip(),
                    "block_type": int(b[6]),
                }
                for b in raw_blocks
                if str(b[4]).strip()
            ]

            tables: list[list[list[str]]] = []
            try:
                finder = page.find_tables()
                for tbl in getattr(finder, "tables", []):
                    extracted = tbl.extract()
                    if extracted:
                        tables.append(
                            [[str(c or "").strip() for c in row] for row in extracted]
                        )
            except Exception as exc:
                warnings.append(f"PyMuPDF find_tables fallback triggered: {type(exc).__name__}")

            if not tables:
                tables = _reconstruct_tables_from_words(raw_words)

            if raw_text:
                text_parts.append(raw_text)

            pages_out.append(
                PyMuPdfPageOutput(
                    page_number=idx + 1,
                    raw_text=raw_text,
                    words=words_dicts,
                    blocks=blocks_dicts,
                    tables=tables,
                    processing_ms=round((time.perf_counter() - tp0) * 1000, 2),
                    warnings=warnings,
                )
            )

        return PyMuPdfDocumentOutput(
            success=True,
            pages=pages_out,
            combined_text="\n".join(text_parts).strip(),
            total_ms=round((time.perf_counter() - t_start) * 1000, 2),
        )
    finally:
        doc.close()
