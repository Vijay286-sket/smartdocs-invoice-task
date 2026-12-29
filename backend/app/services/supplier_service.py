"""Approved Supplier Master service with name normalization and audit logging."""

import hashlib
import hmac
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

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


def normalize_tax_id(tax_id: str | None) -> str:
    """Compare tax IDs without spaces or punctuation: '12 345 678 901' == '12345678901'."""
    return re.sub(r"[^A-Za-z0-9]", "", tax_id or "").upper()


def bank_fingerprint(account: str | None, routing: str | None, key: str) -> str | None:
    """Return a keyed hash of bank details so they can be compared without being stored."""
    if not account:
        return None
    message = f"{account}|{routing or ''}".encode()
    return hmac.new(key.encode(), message, hashlib.sha256).hexdigest()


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
    if matched is None and normalize_tax_id(tax_id):
        matched = db.scalar(
            select(Supplier).where(
                func.upper(
                    func.regexp_replace(Supplier.tax_registration_number, "[^A-Za-z0-9]", "", "g")
                )
                == normalize_tax_id(tax_id)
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
        and normalize_tax_id(tax_id) != normalize_tax_id(matched.tax_registration_number)
    ):
        mismatch = True
    if (
        vendor_name
        and matched.normalized_name
        and normalize_supplier_name(vendor_name) != matched.normalized_name
    ):
        mismatch = True

    return matched, mismatch
