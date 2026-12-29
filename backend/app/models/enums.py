"""Domain enumerations for SmartDocs ORM models."""

from enum import Enum


class UserRole(str, Enum):
    """Authorized user roles within the invoice processing workflow."""

    CLERK = "clerk"
    SUPERVISOR = "supervisor"
    FINANCE_MANAGER = "finance_manager"


class SupplierStatus(str, Enum):
    """Operational status of a supplier."""

    APPROVED = "approved"
    PENDING = "pending"
    ACTIVE = "active"
    ON_HOLD = "on_hold"
    INACTIVE = "inactive"
    BLOCKED = "blocked"


class InvoiceLifecycleStatus(str, Enum):
    """Workflow lifecycle state of an invoice."""

    DRAFT = "draft"
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    EXPORTED = "exported"
    PAID = "paid"
    SUPERSEDED = "superseded"
    VOID = "void"


class InvoiceVerificationStatus(str, Enum):
    """Automated and manual verification outcome."""

    PASSED = "passed"
    NEEDS_REVIEW = "needs_review"
    INVALID = "invalid"


class DuplicateMatchType(str, Enum):
    """Classification of potential duplicate relationships between invoices."""

    EXACT_FILE = "exact_file"
    CONFIRMED_PAID_DUP = "confirmed_paid_dup"
    FUZZY_NEAR_DUP = "fuzzy_near_dup"
    REVISED_INVOICE = "revised_invoice"
    BENIGN_SIMILAR = "benign_similar"


class ReviewDecision(str, Enum):
    """Human review decision for an invoice."""

    APPROVED = "approved"
    REJECTED = "rejected"
    RETURNED_FOR_CORRECTION = "returned_for_correction"


class ExportStatus(str, Enum):
    """Batch export job status."""

    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"


class IntakeStatus(str, Enum):
    """Processing status of an uploaded invoice intake attempt."""

    RECEIVED = "received"
    PROCESSING = "processing"
    COMPLETED = "completed"
    DUPLICATE_QUARANTINED = "duplicate_quarantined"
    PROCESSING_FAILED = "processing_failed"
