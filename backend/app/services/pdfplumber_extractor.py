"""pdfplumber secondary layout and table extraction engine."""

import io
import time
from dataclasses import dataclass, field

import pdfplumber


@dataclass(frozen=True)
class PdfPlumberPageOutput:
    """Raw pdfplumber extraction output for a single page."""

    page_number: int
    raw_text: str
    words: list[dict]
    tables: list[list[list[str]]]
    processing_ms: float
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class PdfPlumberDocumentOutput:
    """Raw pdfplumber extraction output for an entire PDF."""

    success: bool
    pages: list[PdfPlumberPageOutput]
    combined_text: str
    total_ms: float
    error_code: str | None = None
    error_message: str | None = None


def extract_with_pdfplumber(content: bytes) -> PdfPlumberDocumentOutput:
    """Extract embedded text, word bounding boxes, and tables using pdfplumber."""
    t_start = time.perf_counter()
    try:
        pdf = pdfplumber.open(io.BytesIO(content))
    except Exception as exc:
        return PdfPlumberDocumentOutput(
            success=False,
            pages=[],
            combined_text="",
            total_ms=round((time.perf_counter() - t_start) * 1000, 2),
            error_code="PDFPLUMBER_OPEN_ERROR",
            error_message=f"Could not open PDF with pdfplumber: {type(exc).__name__}",
        )

    try:
        pages_out: list[PdfPlumberPageOutput] = []
        text_parts: list[str] = []

        for idx, page in enumerate(pdf.pages):
            tp0 = time.perf_counter()
            warnings: list[str] = []
            raw_text = (page.extract_text() or "").strip()

            words_dicts: list[dict] = []
            try:
                raw_words = page.extract_words() or []
                words_dicts = [
                    {
                        "text": str(w.get("text", "")),
                        "bbox": [
                            round(float(w.get("x0", 0)), 2),
                            round(float(w.get("top", 0)), 2),
                            round(float(w.get("x1", 0)), 2),
                            round(float(w.get("bottom", 0)), 2),
                        ],
                    }
                    for w in raw_words
                ]
            except Exception as exc:
                warnings.append(f"pdfplumber extract_words error: {type(exc).__name__}")

            tables: list[list[list[str]]] = []
            try:
                raw_tables = page.extract_tables() or []
                for tbl in raw_tables:
                    cleaned = [
                        [str(cell or "").replace("\n", " ").strip() for cell in row]
                        for row in tbl
                        if any(str(c or "").strip() for c in row)
                    ]
                    if cleaned:
                        tables.append(cleaned)
            except Exception as exc:
                warnings.append(f"pdfplumber extract_tables error: {type(exc).__name__}")

            if raw_text:
                text_parts.append(raw_text)

            pages_out.append(
                PdfPlumberPageOutput(
                    page_number=idx + 1,
                    raw_text=raw_text,
                    words=words_dicts,
                    tables=tables,
                    processing_ms=round((time.perf_counter() - tp0) * 1000, 2),
                    warnings=warnings,
                )
            )

        return PdfPlumberDocumentOutput(
            success=True,
            pages=pages_out,
            combined_text="\n".join(text_parts).strip(),
            total_ms=round((time.perf_counter() - t_start) * 1000, 2),
        )
    finally:
        pdf.close()
