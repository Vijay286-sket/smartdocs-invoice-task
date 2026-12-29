"""Tests for hybrid PyMuPDF + OpenOCRv2 extraction (mocked unit tests + real ONNX CPU test)."""

import uuid
from decimal import Decimal
from typing import Any

import numpy as np
import pymupdf as fitz
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy.orm import Session

from app.models.enums import SupplierStatus
from app.models.supplier import Supplier
from app.services import invoice_service
from app.services.invoice_parser import parse_invoice_text
from app.services.ocr_service import OpenOCRv2Adapter
from app.services.pdf_extractor import extract_pdf_text


class _MockOcrAdapter:
    """Deterministic mock OCR adapter recording invocation count and returning scripted text."""

    def __init__(self, lines: list[str] | None = None, *, raise_exc: Exception | None = None) -> None:
        self.lines = lines or []
        self.raise_exc = raise_exc
        self.calls = 0

    def recognize_rgb(self, rgb_image: np.ndarray) -> dict[str, Any]:
        self.calls += 1
        assert rgb_image.ndim == 3 and rgb_image.shape[2] == 3
        if self.raise_exc is not None:
            raise self.raise_exc
        return {
            "text": list(self.lines),
            "regions": [{"text": line, "rec_score": 0.95} for line in self.lines],
        }


def _make_digital_pdf(lines: list[str]) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    y = 60
    for line in lines:
        page.insert_text((50, y), line, fontsize=11)
        y += 18
    data = doc.tobytes()
    doc.close()
    return data


def _make_image_only_pdf(lines: list[str]) -> bytes:
    """Render text onto a raster image and embed it into a PDF with zero native text."""
    img = Image.new("RGB", (900, 600), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    y = 40
    for line in lines:
        draw.text((40, y), line, fill=(0, 0, 0))
        y += 32

    import io

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    doc = fitz.open()
    page = doc.new_page(width=900, height=600)
    page.insert_image(fitz.Rect(0, 0, 900, 600), stream=png_bytes)
    data = doc.tobytes()
    doc.close()
    return data


def _make_mixed_pdf(digital_lines: list[str], scanned_lines: list[str]) -> bytes:
    """Create a 2-page PDF: Page 1 digital text, Page 2 raster image only."""
    doc = fitz.open()
    p1 = doc.new_page()
    y = 60
    for line in digital_lines:
        p1.insert_text((50, y), line, fontsize=11)
        y += 18

    scanned_doc = fitz.open(stream=_make_image_only_pdf(scanned_lines), filetype="pdf")
    doc.insert_pdf(scanned_doc)
    scanned_doc.close()
    data = doc.tobytes()
    doc.close()
    return data


def test_digital_pdf_uses_pymupdf_only() -> None:
    """1. Digital PDF: PyMuPDF used; OpenOCR adapter is not invoked."""
    pdf = _make_digital_pdf(
        [
            "Vendor Name: Civic Roadworks Pty Ltd",
            "Invoice Number: DIG-2026-001",
            "Invoice Date: 2026-12-20",
            "Currency: AUD",
            "Total Amount: 110.00",
        ]
    )
    mock = _MockOcrAdapter(lines=["SHOULD NOT BE CALLED"])
    res = extract_pdf_text(pdf, ocr_adapter=mock)

    assert res.success is True
    assert res.extraction_method == "pymupdf"
    assert res.pages_native_text == 1
    assert res.pages_ocr == 0
    assert mock.calls == 0


def test_scanned_pdf_invokes_ocr_and_reaches_parser() -> None:
    """2 & 6. Scanned PDF invokes OpenOCR and feeds extracted text into invoice_parser."""
    pdf = _make_image_only_pdf(["Scanned invoice image"])
    mock = _MockOcrAdapter(
        lines=[
            "Vendor Name: Metro Waste Services",
            "Invoice Number: SCN-2026-002",
            "Invoice Date: 2026-12-21",
            "Currency: AUD",
            "Subtotal: 200.00",
            "Tax Amount: 20.00",
            "Total Amount: 220.00",
        ]
    )
    res = extract_pdf_text(pdf, ocr_adapter=mock)

    assert res.success is True
    assert res.extraction_method == "openocr"
    assert res.pages_native_text == 0
    assert res.pages_ocr == 1
    assert res.ocr_confidence == 0.95
    assert mock.calls == 1

    parsed = parse_invoice_text(res.text, layout_hash=res.layout_hash)
    assert parsed.vendor_name == "Metro Waste Services"
    assert parsed.invoice_number == "SCN-2026-002"
    assert parsed.total_amount == Decimal("220.00")


def test_mixed_pdf_uses_native_and_ocr_in_page_order() -> None:
    """3. Mixed PDF: Page 1 uses PyMuPDF, Page 2 uses OCR, page order preserved."""
    pdf = _make_mixed_pdf(
        digital_lines=[
            "Vendor Name: Hybrid Vendor Pty Ltd",
            "Invoice Number: HYB-2026-003",
            "Invoice Date: 2026-12-22",
            "Currency: AUD",
        ],
        scanned_lines=["Page 2 scanned content"],
    )
    mock = _MockOcrAdapter(
        lines=[
            "Subtotal: 500.00",
            "Tax Amount: 50.00",
            "Total Amount: 550.00",
        ]
    )
    res = extract_pdf_text(pdf, ocr_adapter=mock)

    assert res.success is True
    assert res.extraction_method == "hybrid"
    assert res.page_count == 2
    assert res.pages_native_text == 1
    assert res.pages_ocr == 1
    assert mock.calls == 1
    assert res.text.index("HYB-2026-003") < res.text.index("Total Amount: 550.00")


def test_corrupted_pdf_returns_controlled_failure() -> None:
    """4. Corrupted PDF returns controlled ERR_CORRUPT_FILE failure."""
    res = extract_pdf_text(b"%PDF-1.4\nnot-a-valid-pdf-body")
    assert res.success is False
    assert res.error_code == "ERR_CORRUPT_FILE"
    assert res.extraction_method == "none"


def test_ocr_exception_handled_without_crashing_api(
    client: TestClient,
    monkeypatch,
) -> None:
    """5. OCR exception produces processing_failed intake without crashing the API."""
    pdf = _make_image_only_pdf(["Unreadable scan"])
    failing_mock = _MockOcrAdapter(raise_exc=RuntimeError("ONNX runtime error"))

    orig_extract = invoice_service.extract_pdf_text

    def _patched_extract(content: bytes, **kwargs):
        kwargs["ocr_adapter"] = failing_mock
        return orig_extract(content, **kwargs)

    monkeypatch.setattr(invoice_service, "extract_pdf_text", _patched_extract)

    resp = client.post(
        "/api/v1/invoices/upload",
        files={"file": ("ocr_fail.pdf", pdf, "application/pdf")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["intake"]["intake_status"] == "processing_failed"
    assert body["invoice"] is None
    assert body["verification"]["reasons"][0]["code"] == "OCR_EXTRACTION_FAILED"


def test_duplicate_detection_works_for_ocr_processed_pdfs(
    client: TestClient,
    db_session: Session,
    monkeypatch,
) -> None:
    """7. Duplicate SHA-256 detection still quarantines repeated scanned PDFs."""
    code = f"SUP-{uuid.uuid4().hex[:6].upper()}"
    db_session.add(
        Supplier(
            legal_name="Scanned Supplier Ltd",
            supplier_code=code,
            status=SupplierStatus.ACTIVE,
        )
    )
    db_session.flush()

    inv_num = f"SCN-{uuid.uuid4().hex[:6].upper()}"
    pdf = _make_image_only_pdf([f"Invoice {inv_num}"])
    mock = _MockOcrAdapter(
        lines=[
            "Vendor Name: Scanned Supplier Ltd",
            f"Supplier Code: {code}",
            f"Invoice Number: {inv_num}",
            "Invoice Date: 2026-12-23",
            "Currency: AUD",
            "Site Survey | 1 | 100.00 | 0.00 | 100.00",
            "Subtotal: 100.00",
            "Tax Amount: 10.00",
            "Total Amount: 110.00",
        ]
    )

    orig_extract = invoice_service.extract_pdf_text
    monkeypatch.setattr(
        invoice_service,
        "extract_pdf_text",
        lambda content, **kw: orig_extract(content, **{**kw, "ocr_adapter": mock}),
    )

    first = client.post(
        "/api/v1/invoices/upload",
        files={"file": ("scan_once.pdf", pdf, "application/pdf")},
    )
    assert first.status_code == 200
    assert first.json()["verification"]["verification_status"] == "passed"

    second = client.post(
        "/api/v1/invoices/upload",
        files={"file": ("scan_twice.pdf", pdf, "application/pdf")},
    )
    assert second.status_code == 200
    assert second.json()["is_duplicate"] is True
    assert second.json()["intake"]["intake_status"] == "duplicate_quarantined"


def test_real_openocr_v2_scanned_invoice_integration() -> None:
    """Real OpenOCRv2 ONNX CPU integration test on an image-only PDF (no mocking)."""
    # Render a crisp high-contrast synthetic invoice image using PyMuPDF -> PNG -> image-only PDF
    src_doc = fitz.open()
    src_page = src_doc.new_page(width=600, height=400)
    lines = [
        "Vendor Name: Civic Roadworks Pty Ltd",
        "Invoice Number: REAL-OCR-001",
        "Invoice Date: 2026-12-24",
        "Currency: AUD",
        "Subtotal: 100.00",
        "Tax Amount: 10.00",
        "Total Amount: 110.00",
    ]
    y = 50
    for line in lines:
        src_page.insert_text((40, y), line, fontsize=16)
        y += 34
    png_bytes = src_page.get_pixmap(dpi=200, colorspace=fitz.csRGB, alpha=False).tobytes("png")
    src_doc.close()

    img_doc = fitz.open()
    img_page = img_doc.new_page(width=600, height=400)
    img_page.insert_image(fitz.Rect(0, 0, 600, 400), stream=png_bytes)
    scanned_pdf = img_doc.tobytes()
    img_doc.close()

    adapter = OpenOCRv2Adapter(use_gpu=False)
    res = extract_pdf_text(scanned_pdf, ocr_adapter=adapter)

    assert res.success is True, f"Real OpenOCRv2 failed: {res.error_message}"
    assert res.extraction_method == "openocr"
    assert res.pages_native_text == 0
    assert res.pages_ocr == 1
    assert "REAL-OCR-001" in res.text or "110.00" in res.text


def test_real_openocr_v2_readable_scanned_invoice_parses_all_fields() -> None:
    """Regression: readable image-only invoice PDF extracts & parses supplier, dates, line items, totals."""
    from datetime import date
    from pathlib import Path

    pdf_path = Path(__file__).resolve().parents[2] / "demo_invoices" / "06_synthetic_scanned_readable_invoice.pdf"
    scanned_pdf = pdf_path.read_bytes()

    adapter = OpenOCRv2Adapter(use_gpu=False)
    res = extract_pdf_text(scanned_pdf, ocr_adapter=adapter)

    assert res.success is True, f"Real OpenOCRv2 failed: {res.error_message}"
    assert res.extraction_method == "openocr"
    assert res.pages_native_text == 0
    assert res.pages_ocr == 1
    assert res.ocr_confidence is not None and res.ocr_confidence > 0.8

    parsed = parse_invoice_text(res.text, layout_hash=res.layout_hash)
    assert parsed.vendor_name == "Civic Roadworks Pty Ltd"
    assert parsed.invoice_number == "SYN-SCAN-2026-006"
    assert parsed.invoice_date == date(2026, 12, 24)
    assert parsed.currency == "AUD"
    assert parsed.subtotal == Decimal("1100.00")
    assert parsed.tax_amount == Decimal("110.00")
    assert parsed.total_amount == Decimal("1210.00")
    assert len(parsed.line_items) == 2
    assert parsed.line_items[0].description == "Road Asphalt Patching"
    assert parsed.line_items[0].line_total == Decimal("1100.00")


def test_real_openocr_v2_genuinely_blank_pdf_returns_controlled_failure() -> None:
    """Regression: genuinely blank PDF returns SCANNED_OR_EMPTY_PDF without crashing."""
    from pathlib import Path

    pdf_path = Path(__file__).resolve().parents[2] / "demo_invoices" / "04_synthetic_scanned_empty.pdf"
    blank_pdf = pdf_path.read_bytes()

    adapter = OpenOCRv2Adapter(use_gpu=False)
    res = extract_pdf_text(blank_pdf, ocr_adapter=adapter)

    assert res.success is False
    assert res.error_code == "SCANNED_OR_EMPTY_PDF"
    assert res.pages_native_text == 0
    assert res.pages_ocr == 1
