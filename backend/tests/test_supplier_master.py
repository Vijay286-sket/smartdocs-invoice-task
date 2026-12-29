"""Tests for supplier master matching."""

import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import InvoiceLifecycleStatus, SupplierStatus
from app.models.supplier import Supplier
from app.seed import seed_demo_suppliers
from app.services.invoice_parser import parse_invoice_text
from app.services.supplier_service import match_supplier, normalize_supplier_name
from app.services.verification import verify_invoice_data

_DEMO_DIR = Path(__file__).resolve().parents[2] / "demo_invoices"


def _add_supplier(db: Session, *, legal_name: str, **fields) -> Supplier:
    supplier = Supplier(
        legal_name=legal_name, normalized_name=normalize_supplier_name(legal_name), **fields
    )
    db.add(supplier)
    db.flush()
    return supplier


def test_supplier_master_approved_pending_blocked_and_mismatch(
    client: TestClient,
    db_session: Session,
) -> None:
    """Verify APPROVED, PENDING, BLOCKED, unregistered, and mismatched supplier rules."""
    # 1. Seed Approved Northstar supplier
    seed_demo_suppliers(db_session)
    sup = db_session.scalar(select(Supplier).where(Supplier.supplier_code == "SUP-TEST-001"))
    assert sup.status == SupplierStatus.APPROVED

    # Matching Northstar digital invoice -> verification PASSED, lifecycle IN_REVIEW (never auto-approved)
    pdf_bytes = (_DEMO_DIR / "smartdocs_success_case_digital_invoice.pdf").read_bytes()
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
    pend_sup = _add_supplier(
        db_session,
        supplier_code=pend_code,
        legal_name="Pending Office Co",
        status=SupplierStatus.PENDING,
        tax_registration_number="29PEND1234F1Z5",
    )
    extracted = parse_invoice_text(
        "Vendor Name: Pending Office Co\nInvoice Number: P-001\nInvoice Date: 2026-12-22\nCurrency: INR\nDesk | 1 | 100.00 | 0.00 | 100.00\nSubtotal: 100.00\nTax Amount: 10.00\nTotal Amount: 110.00"
    )
    res_pend = verify_invoice_data(extracted, supplier=pend_sup)
    assert res_pend.verification_status.value == "needs_review"
    assert any(r.code == "REV_SUPPLIER_PENDING" for r in res_pend.reasons)

    # 3. BLOCKED supplier -> INVALID (ERR_BLOCKED_SUPPLIER)
    blk_code = f"SUP-BLK-{uuid.uuid4().hex[:6].upper()}"
    blk_sup = _add_supplier(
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
