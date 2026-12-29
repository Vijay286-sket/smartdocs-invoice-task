"""PDF validation, local storage, and hybrid PyMuPDF + OpenOCRv2 extraction."""

import hashlib
import time
from dataclasses import dataclass, field

import pymupdf as fitz

from app.services.ocr_service import (
    OcrEngineAdapter,
    extract_text_from_rgb_image,
    render_pdf_page_to_rgb,
)
from app.services.pdfplumber_extractor import extract_with_pdfplumber
from app.services.pymupdf_extractor import _reconstruct_tables_from_words


class PDFValidationError(ValueError):
    """Raised when an uploaded file fails basic PDF validation."""


@dataclass(frozen=True)
class PdfExtractionResult:
    """Result of hybrid text extraction from a PDF."""

    success: bool
    text: str
    page_count: int
    layout_hash: str | None
    row_text: str = ""
    extraction_method: str = "pymupdf"  # "pymupdf" | "openocr" | "hybrid" | "none"
    pages_native_text: int = 0
    pages_ocr: int = 0
    ocr_failures: int = 0
    ocr_confidence: float | None = None
    tables: list[list[list[str]]] = field(default_factory=list)
    extraction_warnings: list[str] = field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None


def detect_media_type(content: bytes) -> str | None:
    """Identify the file from its first bytes, never from its name."""
    if content.lstrip()[:5] == b"%PDF-":
        return "application/pdf"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return None


def validate_upload(content: bytes, max_bytes: int) -> tuple[str, str]:
    """Check size and real file type. Return (SHA-256 hex, media type)."""
    if not content:
        raise PDFValidationError("Uploaded file is empty.")
    if len(content) > max_bytes:
        raise PDFValidationError(
            f"Uploaded file exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB."
        )
    media_type = detect_media_type(content)
    if media_type is None:
        raise PDFValidationError("Only PDF, PNG and JPEG invoices are supported.")
    return hashlib.sha256(content).hexdigest(), media_type


def _rows_as_text(words: list[tuple]) -> str:
    """List page words cell by cell, top to bottom, so a label sits next to its value."""
    rows: list[list[tuple]] = []
    for word in sorted(words, key=lambda w: ((w[1] + w[3]) / 2, w[0])):
        middle = (word[1] + word[3]) / 2
        if rows and abs(middle - (rows[-1][0][1] + rows[-1][0][3]) / 2) <= 3.5:
            rows[-1].append(word)
        else:
            rows.append([word])
    cells: list[str] = []
    for row in rows:
        row.sort(key=lambda w: w[0])
        previous_end = None
        for word in row:
            if previous_end is not None and word[0] - previous_end <= 12:
                cells[-1] += f" {word[4]}"
            else:
                cells.append(word[4])
            previous_end = word[2]
    return "\n".join(cells)


def _has_usable_native_text(page_text: str, min_chars: int) -> bool:
    """Determine whether a PDF page has sufficient selectable native text."""
    stripped = page_text.strip()
    if len(stripped) < min_chars:
        return False
    return any(ch.isalnum() for ch in stripped)


def extract_pdf_text(
    content: bytes,
    *,
    ocr_enabled: bool = True,
    ocr_adapter: OcrEngineAdapter | None = None,
    min_native_chars: int = 20,
    ocr_max_pages: int = 20,
    ocr_dpi: int = 200,
    ocr_timeout_seconds: float = 30.0,
) -> PdfExtractionResult:
    """Extract text page-by-page using PyMuPDF first and OpenOCRv2 as fallback."""
    is_pdf = detect_media_type(content) in ("application/pdf", None)
    try:
        doc = fitz.open(stream=content, filetype="pdf" if is_pdf else None)
        if not is_pdf:
            content = doc.convert_to_pdf()
            doc.close()
            doc = fitz.open(stream=content, filetype="pdf")
    except Exception as exc:
        return PdfExtractionResult(
            success=False,
            text="",
            page_count=0,
            layout_hash=None,
            extraction_method="none",
            error_code="ERR_CORRUPT_FILE",
            error_message=f"Could not open PDF document: {type(exc).__name__}",
        )

    try:
        page_count = len(doc)
        pages_text: list[str] = []
        rows_text: list[str] = []
        layout_tokens: list[str] = [f"pages:{page_count}"]
        warnings: list[str] = []
        ocr_confidences: list[float] = []

        pages_native = 0
        pages_ocr = 0
        ocr_failures = 0
        ocr_elapsed = 0.0
        collected_tables: list[list[list[str]]] = []

        plumber_out = extract_with_pdfplumber(content)

        for idx, page in enumerate(doc):
            native_text = page.get_text("text") or ""
            blocks = page.get_text("blocks") or []
            layout_tokens.append(f"p{idx}:b{len(blocks)}")

            if _has_usable_native_text(native_text, min_native_chars):
                pages_text.append(native_text.strip())
                rows_text.append(_rows_as_text(page.get_text("words") or []))
                pages_native += 1
                plumber_page = (
                    plumber_out.pages[idx]
                    if plumber_out.success and idx < len(plumber_out.pages)
                    else None
                )
                if plumber_page and plumber_page.tables:
                    collected_tables.extend(plumber_page.tables)
                else:
                    raw_words = page.get_text("words") or []
                    collected_tables.extend(_reconstruct_tables_from_words(raw_words))
                continue

            if not ocr_enabled:
                if native_text.strip():
                    pages_text.append(native_text.strip())
                    pages_native += 1
                continue

            if pages_ocr >= ocr_max_pages:
                warnings.append(
                    f"Page {idx + 1}: skipped OCR because OCR_MAX_PAGES ({ocr_max_pages}) was reached."
                )
                continue

            if ocr_elapsed >= ocr_timeout_seconds:
                warnings.append(
                    f"Page {idx + 1}: skipped OCR because OCR timeout ({ocr_timeout_seconds}s) was exceeded."
                )
                continue

            t0 = time.monotonic()
            try:
                rgb = render_pdf_page_to_rgb(page, dpi=ocr_dpi)
                ocr_res = extract_text_from_rgb_image(rgb, adapter=ocr_adapter)
            except Exception as exc:
                ocr_failures += 1
                warnings.append(
                    f"Page {idx + 1}: OCR rendering/execution error ({type(exc).__name__})."
                )
                ocr_elapsed += time.monotonic() - t0
                continue

            ocr_elapsed += time.monotonic() - t0
            pages_ocr += 1

            if not ocr_res.success:
                ocr_failures += 1
                warnings.append(
                    f"Page {idx + 1}: {ocr_res.error_message or 'OCR failed.'}"
                )
                continue

            if ocr_res.confidence is not None:
                ocr_confidences.append(ocr_res.confidence)

            if ocr_res.text:
                pages_text.append(ocr_res.text)
                rows_text.append(ocr_res.text)
            else:
                warnings.append(f"Page {idx + 1}: OpenOCRv2 returned no text.")

        full_text = "\n".join(t for t in pages_text if t).strip()
        layout_hash = hashlib.sha256("|".join(layout_tokens).encode("utf-8")).hexdigest()

        if pages_native > 0 and pages_ocr > 0:
            method = "hybrid"
        elif pages_ocr > 0:
            method = "openocr"
        elif pages_native > 0:
            method = "pymupdf"
        else:
            method = "none"

        mean_conf = (
            round(sum(ocr_confidences) / len(ocr_confidences), 4)
            if ocr_confidences
            else None
        )

        if not full_text:
            error_code = "OCR_EXTRACTION_FAILED" if ocr_failures > 0 else "SCANNED_OR_EMPTY_PDF"
            error_message = (
                warnings[0]
                if warnings
                else "PDF contains no extractable text after native and OCR inspection."
            )
            return PdfExtractionResult(
                success=False,
                text="",
                page_count=page_count,
                layout_hash=layout_hash,
                extraction_method=method,
                pages_native_text=pages_native,
                pages_ocr=pages_ocr,
                ocr_failures=ocr_failures,
                ocr_confidence=mean_conf,
                extraction_warnings=warnings,
                error_code=error_code,
                error_message=error_message,
            )

        return PdfExtractionResult(
            success=True,
            text=full_text,
            page_count=page_count,
            row_text="\n".join(rows_text),
            layout_hash=layout_hash,
            extraction_method=method,
            pages_native_text=pages_native,
            pages_ocr=pages_ocr,
            ocr_failures=ocr_failures,
            ocr_confidence=mean_conf,
            tables=collected_tables,
            extraction_warnings=warnings,
        )
    finally:
        doc.close()
