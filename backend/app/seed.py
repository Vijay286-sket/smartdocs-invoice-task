"""Add the synthetic demo suppliers. Existing records are never overwritten.

Run with: python -m app.seed
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.audit_log import AuditLog
from app.models.enums import SupplierStatus
from app.models.supplier import Supplier
from app.services.supplier_service import bank_fingerprint, normalize_supplier_name

_DEMO_SUPPLIERS = (
    {
        "supplier_code": "SUP-TEST-001",
        "legal_name": "Northstar Office Supplies Ltd.",
        "tax_registration_number": "29ABCDE1234F1Z5",
        "email": "billing@example.test",
        "address": "Unit 14, Industrial Estate, Mysuru, Karnataka 570016",
        "currency": "INR",
        "bank": ("0140", "EXAM0000140"),
    },
    {
        "supplier_code": "SUP-TEST-002",
        "legal_name": "BrightWater Plumbing Pty Ltd",
        "tax_registration_number": "12 345 678 901",
        "currency": "AUD",
        "bank": ("12345678", "062000"),
    },
)


def seed_demo_suppliers(db: Session) -> None:
    """Create missing demo suppliers and fill in missing approved bank details."""
    key = get_settings().BANK_FINGERPRINT_KEY
    for record in _DEMO_SUPPLIERS:
        fields = {k: v for k, v in record.items() if k != "bank"}
        bank = {"fingerprint": bank_fingerprint(*record["bank"], key)}
        supplier = db.scalar(
            select(Supplier).where(Supplier.supplier_code == record["supplier_code"])
        )
        if supplier is None:
            supplier = Supplier(
                **fields,
                normalized_name=normalize_supplier_name(record["legal_name"]),
                status=SupplierStatus.APPROVED,
                approved_bank_details=bank,
            )
            action = "SUPPLIER_CREATED"
        elif supplier.approved_bank_details is None:
            supplier.approved_bank_details = bank
            action = "SUPPLIER_BANK_DETAILS_ADDED"
        else:
            continue
        db.add(supplier)
        db.flush()
        db.add(
            AuditLog(
                entity_type="supplier",
                entity_id=supplier.id,
                action=action,
                after_data={"supplier_code": supplier.supplier_code},
                reason="Synthetic demo supplier",
            )
        )
    db.commit()


if __name__ == "__main__":
    from app.db.session import SessionLocal

    if SessionLocal is None:
        raise SystemExit("DATABASE_URL is not configured.")
    with SessionLocal() as session:
        seed_demo_suppliers(session)
    print("Demo suppliers are in place.")
