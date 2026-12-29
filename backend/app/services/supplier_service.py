"""Approved Supplier Master service with name normalization and audit logging."""

import re
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.enums import SupplierStatus
from app.models.supplier import Supplier


def normalize_supplier_name(name: str | None) -> str:
    """Normalize a supplier legal name for deterministic matching."""
    if not name:
        return ""
    cleaned = re.sub(r"[^A-Za-z0-9\s]", " ", name.upper())
    tokens = cleaned.split()
    suffix_map = {
        "LIMITED": "LTD",
        "INCORPORATED": "INC",
        "CORPORATION": "CORP",
        "COMPANY": "CO",
        "PRIVATE": "PVT",
    }
    normalized_tokens = [suffix_map.get(t, t) for t in tokens]
    return " ".join(normalized_tokens)


def match_supplier(
    db: Session,
    *,
    supplier_code: str | None = None,
    tax_id: str | None = None,
    vendor_name: str | None = None,
) -> tuple[Supplier | None, bool]:
    """Match extracted supplier details against the Supplier Master.

    Returns (matched_supplier, identity_mismatch_detected).
    Never creates or approves a supplier record automatically.
    """
    matched: Supplier | None = None

    if supplier_code:
        matched = db.scalar(
            select(Supplier).where(Supplier.supplier_code == supplier_code.strip())
        )
    if matched is None and tax_id:
        matched = db.scalar(
            select(Supplier).where(
                func.upper(Supplier.tax_registration_number) == tax_id.strip().upper()
            )
        )
    if matched is None and vendor_name:
        norm = normalize_supplier_name(vendor_name)
        if norm:
            matched = db.scalar(
                select(Supplier).where(Supplier.normalized_name == norm)
            )
        if matched is None:
            matched = db.scalar(
                select(Supplier).where(
                    func.lower(Supplier.legal_name) == vendor_name.strip().lower()
                )
            )

    if matched is None:
        return None, False

    # Detect supplier identity mismatch (e.g., extracted tax ID differs from master)
    mismatch = False
    if (
        tax_id
        and matched.tax_registration_number
        and tax_id.strip().upper() != matched.tax_registration_number.strip().upper()
    ):
        mismatch = True
    if (
        vendor_name
        and matched.normalized_name
        and normalize_supplier_name(vendor_name) != matched.normalized_name
    ):
        mismatch = True

    return matched, mismatch


def upsert_synthetic_supplier(
    db: Session,
    *,
    supplier_code: str,
    legal_name: str,
    status: SupplierStatus,
    tax_registration_number: str | None = None,
    email: str | None = None,
    address: str | None = None,
    currency: str | None = None,
    reason: str = "Seeded synthetic supplier master record",
) -> Supplier:
    """Create or update a supplier master record with an audit trail."""
    existing = db.scalar(
        select(Supplier).where(Supplier.supplier_code == supplier_code)
    )
    norm = normalize_supplier_name(legal_name)

    if existing is None:
        supplier = Supplier(
            supplier_code=supplier_code,
            legal_name=legal_name,
            normalized_name=norm,
            tax_registration_number=tax_registration_number,
            email=email,
            address=address,
            currency=currency,
            status=status,
        )
        db.add(supplier)
        db.flush()
        db.add(
            AuditLog(
                entity_type="supplier",
                entity_id=supplier.id,
                action="SUPPLIER_CREATED",
                after_data={
                    "supplier_code": supplier_code,
                    "legal_name": legal_name,
                    "status": status.value,
                },
                reason=reason,
            )
        )
        return supplier

    before_status = existing.status.value
    existing.legal_name = legal_name
    existing.normalized_name = norm
    existing.tax_registration_number = tax_registration_number
    existing.email = email
    existing.address = address
    existing.currency = currency
    existing.status = status
    db.flush()
    db.add(
        AuditLog(
            entity_type="supplier",
            entity_id=existing.id,
            action="SUPPLIER_UPDATED",
            before_data={"status": before_status},
            after_data={"status": status.value},
            reason=reason,
        )
    )
    return existing


def seed_northstar_supplier(db: Session) -> Supplier:
    """Idempotently seed the synthetic Northstar Office Supplies Ltd. master record."""
    return upsert_synthetic_supplier(
        db,
        supplier_code="SUP-TEST-001",
        legal_name="Northstar Office Supplies Ltd.",
        status=SupplierStatus.APPROVED,
        tax_registration_number="29ABCDE1234F1Z5",
        email="billing@example.test",
        address="Unit 14, Industrial Estate, Mysuru, Karnataka 570016",
        currency="INR",
        reason="Seeded synthetic Northstar Office Supplies Ltd. test supplier",
    )
