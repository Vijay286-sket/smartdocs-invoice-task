"""Page-level extraction orchestration and 3-engine benchmark comparator."""

import time
from dataclasses import dataclass, field
from typing import Any

import pymupdf as fitz

from app.schemas.invoice import ExtractedInvoiceData
from app.services.invoice_parser import parse_invoice_text
from app.services.ocr_service import (
    OcrEngineAdapter,
    extract_text_from_rgb_image,
    render_pdf_page_to_rgb,
)
from app.services.pdfplumber_extractor import (
    PdfPlumberDocumentOutput,
    extract_with_pdfplumber,
)
from app.services.pymupdf_extractor import (
    PyMuPdfDocumentOutput,
    extract_with_pymupdf,
)


@dataclass(frozen=True)
class EngineDisagreement:
    """Recorded discrepancy between two extraction engines on a normalized field."""

    field_name: str
    values_by_engine: dict[str, Any]


@dataclass(frozen=True)
class EngineBenchmarkEntry:
    """Independent benchmark result for a single extraction engine."""

    engine: str
    success: bool
    raw_text: str
    tables: list[list[list[str]]]
    parsed_fields: ExtractedInvoiceData | None
    processing_ms: float
    ocr_confidence: float | None = None
    warnings: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass(frozen=True)
class OrchestratedExtractionResult:
    """Combined page-level orchestration preserving raw per-engine outputs."""

    success: bool
    extraction_method: str  # "pymupdf" | "hybrid" | "openocr" | "none"
    combined_text: str
    combined_tables: list[list[list[str]]]
    normalized_fields: ExtractedInvoiceData | None
    pymupdf_output: PyMuPdfDocumentOutput | None
    pdfplumber_output: PdfPlumberDocumentOutput | None
    ocr_pages_text: dict[int, str]
    ocr_confidence: float | None
    disagreements: list[EngineDisagreement]
    warnings: list[str] = field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None


_COMPARE_FIELDS = (
    "vendor_name",
    "vendor_tax_id",
    "invoice_number",
    "invoice_date",
    "due_date",
    "currency",
    "subtotal",
    "tax_amount",
    "total_amount",
)


def compare_engine_fields(
    parsed_by_engine: dict[str, ExtractedInvoiceData],
) -> list[EngineDisagreement]:
    """Compare normalized extracted fields across engines and flag disagreements."""
    disagreements: list[EngineDisagreement] = []
    if len(parsed_by_engine) < 2:
        return disagreements

    for field_name in _COMPARE_FIELDS:
        values: dict[str, Any] = {}
        distinct_non_empty: set[str] = set()
        for eng, data in parsed_by_engine.items():
            val = getattr(data, field_name)
            values[eng] = str(val) if val is not None else None
            if val is not None:
                distinct_non_empty.add(str(val).strip().lower())
        if len(distinct_non_empty) > 1:
            disagreements.append(
                EngineDisagreement(field_name=field_name, values_by_engine=values)
            )
    return disagreements


def _has_usable_text(text: str, min_chars: int) -> bool:
    s = text.strip()
    return len(s) >= min_chars and any(ch.isalnum() for ch in s)


def orchestrate_pdf_extraction(
    content: bytes,
    *,
    ocr_enabled: bool = True,
    ocr_adapter: OcrEngineAdapter | None = None,
    min_native_chars: int = 30,
    ocr_max_pages: int = 20,
    ocr_dpi: int = 200,
) -> OrchestratedExtractionResult:
    """Run page-level PyMuPDF + pdfplumber + OpenOCRv2 orchestration."""
    pymupdf_out = extract_with_pymupdf(content)
    if not pymupdf_out.success:
        return OrchestratedExtractionResult(
            success=False,
            extraction_method="none",
            combined_text="",
            combined_tables=[],
            normalized_fields=None,
            pymupdf_output=pymupdf_out,
            pdfplumber_output=None,
            ocr_pages_text={},
            ocr_confidence=None,
            disagreements=[],
            error_code=pymupdf_out.error_code,
            error_message=pymupdf_out.error_message,
        )

    plumber_out = extract_with_pdfplumber(content)
    warnings: list[str] = []
    ocr_pages_text: dict[int, str] = {}
    ocr_confidences: list[float] = []
    page_texts: list[str] = []
    combined_tables: list[list[list[str]]] = []

    pages_native = 0
    pages_ocr = 0

    doc = fitz.open(stream=content, filetype="pdf")
    try:
        for p in pymupdf_out.pages:
            idx = p.page_number - 1
            if _has_usable_text(p.raw_text, min_native_chars):
                page_texts.append(p.raw_text)
                pages_native += 1
                # Prefer pdfplumber tables when available, else PyMuPDF coordinate tables
                plumber_page = (
                    plumber_out.pages[idx]
                    if plumber_out.success and idx < len(plumber_out.pages)
                    else None
                )
                if plumber_page and plumber_page.tables:
                    combined_tables.extend(plumber_page.tables)
                elif p.tables:
                    combined_tables.extend(p.tables)
                continue

            if not ocr_enabled or pages_ocr >= ocr_max_pages:
                continue

            rgb = render_pdf_page_to_rgb(doc[idx], dpi=ocr_dpi)
            ocr_res = extract_text_from_rgb_image(rgb, adapter=ocr_adapter)
            pages_ocr += 1
            if ocr_res.success and ocr_res.text:
                ocr_pages_text[p.page_number] = ocr_res.text
                page_texts.append(ocr_res.text)
                if ocr_res.confidence is not None:
                    ocr_confidences.append(ocr_res.confidence)
            elif not ocr_res.success:
                warnings.append(
                    f"Page {p.page_number}: {ocr_res.error_message or 'OCR failed'}"
                )
    finally:
        doc.close()

    combined_text = "\n".join(page_texts).strip()
    if pages_native > 0 and pages_ocr > 0:
        method = "hybrid"
    elif pages_ocr > 0:
        method = "openocr"
    elif pages_native > 0:
        method = "pymupdf"
    else:
        method = "none"

    parsed_by_engine: dict[str, ExtractedInvoiceData] = {}
    if pymupdf_out.combined_text:
        pymupdf_tables = [t for p in pymupdf_out.pages for t in p.tables]
        parsed_by_engine["pymupdf"] = parse_invoice_text(
            pymupdf_out.combined_text, tables=pymupdf_tables
        )
    if plumber_out.success and plumber_out.combined_text:
        plumber_tables = [t for p in plumber_out.pages for t in p.tables]
        parsed_by_engine["pdfplumber"] = parse_invoice_text(
            plumber_out.combined_text, tables=plumber_tables
        )
    if ocr_pages_text:
        ocr_combined = "\n".join(ocr_pages_text[k] for k in sorted(ocr_pages_text))
        parsed_by_engine["openocr"] = parse_invoice_text(ocr_combined)

    disagreements = compare_engine_fields(parsed_by_engine)
    if disagreements:
        warnings.append(
            "Engine disagreement detected on: "
            + ", ".join(d.field_name for d in disagreements)
        )

    normalized = (
        parse_invoice_text(combined_text, tables=combined_tables)
        if combined_text
        else None
    )

    mean_conf = (
        round(sum(ocr_confidences) / len(ocr_confidences), 4)
        if ocr_confidences
        else None
    )

    if not combined_text:
        return OrchestratedExtractionResult(
            success=False,
            extraction_method=method,
            combined_text="",
            combined_tables=[],
            normalized_fields=None,
            pymupdf_output=pymupdf_out,
            pdfplumber_output=plumber_out,
            ocr_pages_text=ocr_pages_text,
            ocr_confidence=mean_conf,
            disagreements=disagreements,
            warnings=warnings,
            error_code="SCANNED_OR_EMPTY_PDF",
            error_message="No usable text extracted across PyMuPDF, pdfplumber, and OpenOCRv2.",
        )

    return OrchestratedExtractionResult(
        success=True,
        extraction_method=method,
        combined_text=combined_text,
        combined_tables=combined_tables,
        normalized_fields=normalized,
        pymupdf_output=pymupdf_out,
        pdfplumber_output=plumber_out,
        ocr_pages_text=ocr_pages_text,
        ocr_confidence=mean_conf,
        disagreements=disagreements,
        warnings=warnings,
    )


def benchmark_all_engines(
    content: bytes,
    *,
    ocr_adapter: OcrEngineAdapter | None = None,
    ocr_dpi: int = 200,
) -> list[EngineBenchmarkEntry]:
    """Independently run PyMuPDF, pdfplumber, and OpenOCRv2 on a PDF for benchmarking."""
    results: list[EngineBenchmarkEntry] = []

    # 1. PyMuPDF
    pm = extract_with_pymupdf(content)
    pm_tables = [t for p in pm.pages for t in p.tables]
    pm_parsed = (
        parse_invoice_text(pm.combined_text, tables=pm_tables)
        if pm.success and pm.combined_text
        else None
    )
    results.append(
        EngineBenchmarkEntry(
            engine="pymupdf",
            success=pm.success and bool(pm.combined_text),
            raw_text=pm.combined_text,
            tables=pm_tables,
            parsed_fields=pm_parsed,
            processing_ms=pm.total_ms,
            warnings=[w for p in pm.pages for w in p.warnings],
            error=pm.error_message,
        )
    )

    # 2. pdfplumber
    pp = extract_with_pdfplumber(content)
    pp_tables = [t for p in pp.pages for t in p.tables]
    pp_parsed = (
        parse_invoice_text(pp.combined_text, tables=pp_tables)
        if pp.success and pp.combined_text
        else None
    )
    results.append(
        EngineBenchmarkEntry(
            engine="pdfplumber",
            success=pp.success and bool(pp.combined_text),
            raw_text=pp.combined_text,
            tables=pp_tables,
            parsed_fields=pp_parsed,
            processing_ms=pp.total_ms,
            warnings=[w for p in pp.pages for w in p.warnings],
            error=pp.error_message,
        )
    )

    # 3. OpenOCRv2 (always renders pages and runs OCR independently for benchmark)
    t0 = time.perf_counter()
    ocr_texts: list[str] = []
    ocr_confs: list[float] = []
    ocr_warnings: list[str] = []
    ocr_error: str | None = None
    try:
        doc = fitz.open(stream=content, filetype="pdf")
        try:
            for idx, page in enumerate(doc):
                rgb = render_pdf_page_to_rgb(page, dpi=ocr_dpi)
                res = extract_text_from_rgb_image(rgb, adapter=ocr_adapter)
                if res.success and res.text:
                    ocr_texts.append(res.text)
                    if res.confidence is not None:
                        ocr_confs.append(res.confidence)
                elif not res.success:
                    ocr_warnings.append(
                        f"Page {idx + 1}: {res.error_message or 'OCR failed'}"
                    )
        finally:
            doc.close()
    except Exception as exc:
        ocr_error = f"{type(exc).__name__}: {exc}"

    ocr_ms = round((time.perf_counter() - t0) * 1000, 2)
    ocr_combined = "\n".join(ocr_texts).strip()
    ocr_parsed = parse_invoice_text(ocr_combined) if ocr_combined else None
    mean_conf = round(sum(ocr_confs) / len(ocr_confs), 4) if ocr_confs else None

    results.append(
        EngineBenchmarkEntry(
            engine="openocr",
            success=bool(ocr_combined) and ocr_error is None,
            raw_text=ocr_combined,
            tables=[],
            parsed_fields=ocr_parsed,
            processing_ms=ocr_ms,
            ocr_confidence=mean_conf,
            warnings=ocr_warnings,
            error=ocr_error,
        )
    )

    return results
