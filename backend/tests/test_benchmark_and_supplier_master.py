"""Tests for 3-engine extraction benchmark and Approved Supplier Master."""

import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import InvoiceLifecycleStatus, SupplierStatus
from app.models.supplier import Supplier
from app.services.extraction_orchestrator import (
    benchmark_all_engines,
    compare_engine_fields,
    orchestrate_pdf_extraction,
)
from app.services.invoice_parser import parse_invoice_text
from app.services.ocr_service import get_ocr_adapter
from app.services.supplier_service import (
    match_supplier,
    normalize_supplier_name,
    seed_northstar_supplier,
    upsert_synthetic_supplier,
)
from app.services.verification import verify_invoice_data

_DEMO_DIR = Path(__file__).resolve().parents[2] / "demo_invoices"


def test_northstar_digital_pdf_three_engines() -> None:
    """Digital Northstar PDF: PyMuPDF & pdfplumber extract text/tables; OpenOCRv2 runs for benchmark."""
    pdf_bytes = (_DEMO_DIR / "smartdocs_success_case_digital_invoice.pdf").read_bytes()
    results = benchmark_all_engines(pdf_bytes, ocr_adapter=get_ocr_adapter())
    by_engine = {r.engine: r for r in results}

    for eng in ("pymupdf", "pdfplumber", "openocr"):
        r = by_engine[eng]
        assert r.success is True
        assert r.parsed_fields is not None
        p = r.parsed_fields
        assert normalize_supplier_name(p.vendor_name) == "NORTHSTAR OFFICE SUPPLIES LTD"
        assert p.invoice_number == "NS-2026-014"
        assert p.invoice_date == date(2026, 12, 22)
        assert p.due_date == date(2027, 1, 21)
        assert p.currency == "INR"
        assert p.subtotal == Decimal("14700.00")
        assert p.tax_amount == Decimal("2646.00")
        assert p.total_amount == Decimal("17346.00")
        assert len(p.line_items) == 3

    assert len(by_engine["pymupdf"].tables) >= 1
    assert len(by_engine["pdfplumber"].tables) >= 1
    assert by_engine["openocr"].ocr_confidence is not None


def test_northstar_scanned_pdf_orchestration() -> None:
    """Scanned Northstar PDF: PyMuPDF/pdfplumber find 0 native text; OpenOCRv2 extracts all fields."""
    pdf_bytes = (_DEMO_DIR / "smartdocs_success_case_scanned_invoice.pdf").read_bytes()
    orch = orchestrate_pdf_extraction(pdf_bytes, ocr_adapter=get_ocr_adapter())

    assert orch.success is True
    assert orch.extraction_method == "openocr"
    assert orch.pymupdf_output is not None and orch.pymupdf_output.combined_text == ""
    assert orch.pdfplumber_output is not None and orch.pdfplumber_output.combined_text == ""
    assert orch.normalized_fields is not None
    p = orch.normalized_fields
    assert p.invoice_number == "NS-2026-014"
    assert p.subtotal == Decimal("14700.00")
    assert p.tax_amount == Decimal("2646.00")
    assert p.total_amount == Decimal("17346.00")
    assert len(p.line_items) == 3


def test_engine_disagreement_detection() -> None:
    """Orchestrator flags disagreements when two engines parse conflicting totals."""
    a = parse_invoice_text(
        "Vendor Name: Northstar Office Supplies Ltd.\nInvoice Number: NS-1\nTotal Amount: 100.00"
    )
    b = parse_invoice_text(
        "Vendor Name: Northstar Office Supplies Ltd.\nInvoice Number: NS-1\nTotal Amount: 120.00"
    )
    diffs = compare_engine_fields({"pymupdf": a, "openocr": b})
    assert any(d.field_name == "total_amount" for d in diffs)


def test_supplier_master_approved_pending_blocked_and_mismatch(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify APPROVED, PENDING, BLOCKED, unregistered, and mismatched supplier rules."""
    # 1. Seed Approved Northstar supplier
    sup = seed_northstar_supplier(db_session)
    assert sup.status == SupplierStatus.APPROVED

    # Matching Northstar digital invoice -> verification PASSED, lifecycle IN_REVIEW (never auto-approved)
    pdf_bytes = (_DEMO_DIR / "smartdocs_success_case_digital_invoice.pdf").read_bytes()
    # Add a tiny PDF comment suffix? No, test_hybrid/workflow may not have uploaded this file in rolled-back tx.
    resp = client.post(
        "/api/v1/invoices/upload",
        files={"file": ("northstar_digital.pdf", pdf_bytes, "application/pdf")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["verification"]["verification_status"] == "passed"
    assert body["invoice"]["supplier_id"] == str(sup.id)
    assert body["invoice"]["lifecycle_status"] == InvoiceLifecycleStatus.IN_REVIEW.value

    # 2. PENDING supplier -> NEEDS_REVIEW (REV_SUPPLIER_PENDING)
    pend_code = f"SUP-PEND-{uuid.uuid4().hex[:6].upper()}"
    pend_sup = upsert_synthetic_supplier(
        db_session,
        supplier_code=pend_code,
        legal_name="Pending Office Co",
        status=SupplierStatus.PENDING,
        tax_registration_number="29PEND1234F1Z5",
    )
    extracted = parse_invoice_text(
        "Vendor Name: Pending Office Co\nInvoice Number: P-001\nInvoice Date: 2026-12-22\nCurrency: INR\nSubtotal: 100.00\nTax Amount: 10.00\nTotal Amount: 110.00"
    )
    res_pend = verify_invoice_data(extracted, supplier=pend_sup)
    assert res_pend.verification_status.value == "needs_review"
    assert any(r.code == "REV_SUPPLIER_PENDING" for r in res_pend.reasons)

    # 3. BLOCKED supplier -> INVALID (ERR_BLOCKED_SUPPLIER)
    blk_code = f"SUP-BLK-{uuid.uuid4().hex[:6].upper()}"
    blk_sup = upsert_synthetic_supplier(
        db_session,
        supplier_code=blk_code,
        legal_name="Blocked Vendor Ltd",
        status=SupplierStatus.BLOCKED,
        tax_registration_number="29BLKD1234F1Z5",
    )
    res_blk = verify_invoice_data(extracted, supplier=blk_sup)
    assert res_blk.verification_status.value == "invalid"
    assert any(r.code == "ERR_BLOCKED_SUPPLIER" for r in res_blk.reasons)

    # 4. Identity mismatch (matching name, wrong GSTIN) -> NEEDS_REVIEW (REV_SUPPLIER_MISMATCH)
    matched, mismatch = match_supplier(
        db_session,
        vendor_name="Northstar Office Supplies Ltd.",
        tax_id="29WRONG9999F1Z5",
    )
    assert matched is not None and mismatch is True
    res_mis = verify_invoice_data(
        extracted, supplier=matched, supplier_identity_mismatch=True
    )
    assert res_mis.verification_status.value == "needs_review"
    assert any(r.code == "REV_SUPPLIER_MISMATCH" for r in res_mis.reasons)

    # 5. Unregistered supplier does not auto-create a supplier row
    before_count = len(db_session.scalars(select(Supplier)).all())
    unknown_matched, _ = match_supplier(
        db_session, vendor_name="Brand New Unregistered Co"
    )
    assert unknown_matched is None
    assert len(db_session.scalars(select(Supplier)).all()) == before_count
