"""Reproducible end-to-end tests for SmartDocs invoice upload, extraction, verification, and review."""

import uuid

import pymupdf as fitz
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.enums import SupplierStatus
from app.models.supplier import Supplier


def _make_pdf(lines: list[str]) -> bytes:
    """Create an in-memory text-based PDF using PyMuPDF."""
    doc = fitz.open()
    page = doc.new_page()
    y = 60
    for line in lines:
        page.insert_text((50, y), line, fontsize=11)
        y += 18
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def _make_blank_pdf() -> bytes:
    """Create an in-memory PDF with no extractable text (simulates scanned/image-only PDF)."""
    doc = fitz.open()
    doc.new_page()
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def _seed_active_supplier(db: Session, code: str, name: str) -> Supplier:
    supplier = Supplier(
        legal_name=name,
        supplier_code=code,
        tax_registration_number=f"ABN-{uuid.uuid4().hex[:8].upper()}",
        status=SupplierStatus.ACTIVE,
    )
    db.add(supplier)
    db.flush()
    return supplier


def test_1_valid_invoice_passes_verification(
    client: TestClient,
    db_session: Session,
) -> None:
    """Case 1: Registered supplier + valid fields + matching totals -> passed."""
    code = f"SUP-{uuid.uuid4().hex[:6].upper()}"
    _seed_active_supplier(db_session, code=code, name="Civic Roadworks Pty Ltd")

    pdf = _make_pdf(
        [
            "Vendor Name: Civic Roadworks Pty Ltd",
            f"Supplier Code: {code}",
            f"Invoice Number: INV-{uuid.uuid4().hex[:6].upper()}",
            "Invoice Date: 2026-12-15",
            "Due Date: 2027-01-15",
            "Currency: AUD",
            "Road Asphalt Patching | 2 | 500.00 | 100.00 | 1100.00",
            "Traffic Cone Rental | 1 | 100.00 | 10.00 | 110.00",
            "Subtotal: 1100.00",
            "Tax Amount: 110.00",
            "Total Amount: 1210.00",
        ]
    )

    resp = client.post(
        "/api/v1/invoices/upload",
        files={"file": ("valid_invoice.pdf", pdf, "application/pdf")},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["is_duplicate"] is False
    assert body["intake"]["intake_status"] == "completed"
    assert body["verification"]["verification_status"] == "passed"
    assert body["invoice"]["total_amount"] == "1210.0000"
    assert len(body["invoice"]["line_items"]) == 2


def test_2_exact_file_duplicate_is_quarantined(
    client: TestClient,
    db_session: Session,
) -> None:
    """Case 2: Uploading identical PDF twice quarantines the second intake."""
    code = f"SUP-{uuid.uuid4().hex[:6].upper()}"
    _seed_active_supplier(db_session, code=code, name="Metro Waste Services")

    pdf = _make_pdf(
        [
            "Vendor Name: Metro Waste Services",
            f"Supplier Code: {code}",
            f"Invoice Number: INV-{uuid.uuid4().hex[:6].upper()}",
            "Invoice Date: 2026-12-10",
            "Currency: AUD",
            "Subtotal: 200.00",
            "Tax Amount: 20.00",
            "Total Amount: 220.00",
        ]
    )

    first = client.post(
        "/api/v1/invoices/upload",
        files={"file": ("dup_test.pdf", pdf, "application/pdf")},
    )
    assert first.status_code == 200
    first_intake_id = first.json()["intake"]["id"]
    first_invoice_id = first.json()["invoice"]["id"]

    second = client.post(
        "/api/v1/invoices/upload",
        files={"file": ("dup_test_copy.pdf", pdf, "application/pdf")},
    )
    assert second.status_code == 200
    sec_body = second.json()
    assert sec_body["is_duplicate"] is True
    assert sec_body["intake"]["intake_status"] == "duplicate_quarantined"
    assert sec_body["intake"]["duplicate_of_intake_id"] == first_intake_id
    assert sec_body["intake"]["invoice_id"] == first_invoice_id
    codes = [r["code"] for r in sec_body["verification"]["reasons"]]
    assert "ERR_DUP_SUBMISSION" in codes


def test_3_total_mismatch_fails_arithmetic_check(
    client: TestClient,
    db_session: Session,
) -> None:
    """Case 3: Subtotal + Tax != Total triggers HEADER_TOTAL_MISMATCH (invalid)."""
    code = f"SUP-{uuid.uuid4().hex[:6].upper()}"
    _seed_active_supplier(db_session, code=code, name="Parks & Gardens Co")

    pdf = _make_pdf(
        [
            "Vendor Name: Parks & Gardens Co",
            f"Supplier Code: {code}",
            f"Invoice Number: INV-{uuid.uuid4().hex[:6].upper()}",
            "Invoice Date: 2026-12-12",
            "Currency: AUD",
            "Lawn Maintenance | 1 | 300.00 | 30.00 | 330.00",
            "Subtotal: 300.00",
            "Tax Amount: 30.00",
            "Total Amount: 999.00",
        ]
    )

    resp = client.post(
        "/api/v1/invoices/upload",
        files={"file": ("mismatch.pdf", pdf, "application/pdf")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["verification"]["verification_status"] == "invalid"
    codes = [r["code"] for r in body["verification"]["reasons"]]
    assert "ERR_TOTAL_MISMATCH" in codes


def test_4_missing_required_fields_flagged(client: TestClient) -> None:
    """Case 4: Missing invoice number and total amount are flagged, never invented."""
    pdf = _make_pdf(
        [
            "Vendor Name: Unregistered Consulting Group",
            "Invoice Date: 2026-12-14",
            "Currency: AUD",
            f"Reference Note: {uuid.uuid4().hex}",
        ]
    )

    resp = client.post(
        "/api/v1/invoices/upload",
        files={"file": ("missing_fields.pdf", pdf, "application/pdf")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["verification"]["verification_status"] == "invalid"
    codes = [r["code"] for r in body["verification"]["reasons"]]
    assert "REV_MISSING_FIELD" in codes
    assert "REV_NEW_SUPPLIER" in codes


def test_5_scanned_or_empty_pdf_returns_clear_failure(client: TestClient) -> None:
    """Case 5: PDF with no extractable text fails honestly without fake OCR."""
    pdf = _make_blank_pdf()

    resp = client.post(
        "/api/v1/invoices/upload",
        files={"file": ("scanned_empty.pdf", pdf, "application/pdf")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["intake"]["intake_status"] == "processing_failed"
    assert body["invoice"] is None
    codes = [r["code"] for r in body["verification"]["reasons"]]
    assert "SCANNED_OR_EMPTY_PDF" in codes


def test_6_manual_correction_and_human_review_workflow(
    client: TestClient,
    db_session: Session,
) -> None:
    """Case 6: Clerk corrects total; maker-checker blocks self-approval; supervisor approves."""
    code = f"SUP-{uuid.uuid4().hex[:6].upper()}"
    _seed_active_supplier(db_session, code=code, name="City Lighting Ltd")

    pdf = _make_pdf(
        [
            "Vendor Name: City Lighting Ltd",
            f"Supplier Code: {code}",
            f"Invoice Number: INV-{uuid.uuid4().hex[:6].upper()}",
            "Invoice Date: 2026-12-18",
            "Currency: AUD",
            "Lamp Repair | 1 | 100.00 | 0.00 | 100.00",
            "Subtotal: 100.00",
            "Tax Amount: 10.00",
            "Total Amount: 150.00",  # intentional mismatch
        ]
    )

    up = client.post(
        "/api/v1/invoices/upload",
        files={"file": ("review_flow.pdf", pdf, "application/pdf")},
    )
    invoice_id = up.json()["invoice"]["id"]
    assert up.json()["invoice"]["verification_status"] == "invalid"

    # Clerk corrects total_amount -> verification_status becomes passed
    patch_resp = client.patch(
        f"/api/v1/invoices/{invoice_id}",
        json={
            "total_amount": "110.00",
            "actor_email": "clerk@council.local",
            "reason": "Fixed OCR/typo in total amount",
        },
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["verification_status"] == "passed"

    # Same clerk cannot approve their own correction (maker-checker)
    self_approve = client.post(
        f"/api/v1/invoices/{invoice_id}/reviews",
        json={
            "reviewer_email": "clerk@council.local",
            "reviewer_name": "Council Clerk",
            "decision": "approved",
            "comments": "Self-approval attempt",
        },
    )
    assert self_approve.status_code == 400

    # Different supervisor approves
    sup_approve = client.post(
        f"/api/v1/invoices/{invoice_id}/reviews",
        json={
            "reviewer_email": "supervisor@council.local",
            "reviewer_name": "Finance Supervisor",
            "decision": "approved",
            "comments": "Verified against PO and totals match.",
        },
    )
    assert sup_approve.status_code == 200
    assert sup_approve.json()["decision"] == "approved"

    detail = client.get(f"/api/v1/invoices/{invoice_id}")
    assert detail.status_code == 200
    assert detail.json()["lifecycle_status"] == "approved"
    assert len(detail.json()["reviews"]) == 1
