"""ORM model registry for SmartDocs."""

from app.models.audit_log import AuditLog
from app.models.document import InvoiceDocument
from app.models.duplicate_match import InvoiceDuplicateMatch
from app.models.enums import (
    DuplicateMatchType,
    ExportStatus,
    IntakeStatus,
    InvoiceLifecycleStatus,
    InvoiceVerificationStatus,
    ReviewDecision,
    SupplierStatus,
    UserRole,
)
from app.models.intake import InvoiceIntake
from app.models.invoice import Invoice, InvoiceLineItem
from app.models.invoice_export import InvoiceExport
from app.models.invoice_review import InvoiceReview
from app.models.supplier import Supplier
from app.models.user import User

__all__ = [
    "InvoiceDocument",
    "AuditLog",
    "DuplicateMatchType",
    "ExportStatus",
    "IntakeStatus",
    "Invoice",
    "InvoiceDuplicateMatch",
    "InvoiceExport",
    "InvoiceIntake",
    "InvoiceLifecycleStatus",
    "InvoiceLineItem",
    "InvoiceReview",
    "InvoiceVerificationStatus",
    "ReviewDecision",
    "Supplier",
    "SupplierStatus",
    "User",
    "UserRole",
]
