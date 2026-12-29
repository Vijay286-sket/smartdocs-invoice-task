"""Pydantic v2 schemas for invoice upload, extraction, verification, and review."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import (
    DuplicateMatchType,
    IntakeStatus,
    InvoiceLifecycleStatus,
    InvoiceVerificationStatus,
    ReviewDecision,
)


class InvoiceLineItemInput(BaseModel):
    """Line item payload used for extraction and manual correction."""

    description: str = Field(..., min_length=1)
    # Negative values are allowed: credit notes and discounts use them.
    quantity: Decimal
    unit_price: Decimal
    tax_amount: Decimal = Decimal("0.00")
    line_total: Decimal


class InvoiceLineItemRead(InvoiceLineItemInput):
    """Persisted invoice line item response."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    invoice_id: uuid.UUID


class ExtractedInvoiceData(BaseModel):
    """Structured fields deterministically extracted from PDF text."""

    vendor_name: str | None = None
    vendor_tax_id: str | None = None
    supplier_code: str | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    currency: str | None = None
    subtotal: Decimal | None = None
    tax_amount: Decimal | None = None
    total_amount: Decimal | None = None
    line_items: list[InvoiceLineItemInput] = Field(default_factory=list)
    layout_hash: str | None = None
    bank_account: str | None = None
    bank_routing: str | None = None
    is_credit_note: bool = False


class VerificationReason(BaseModel):
    """Deterministic verification finding with machine-readable reason code."""

    code: str
    severity: str  # "error" | "warning" | "info"
    message: str


class VerificationResult(BaseModel):
    """Overall verification status and explanatory reason codes."""

    verification_status: InvoiceVerificationStatus
    reasons: list[VerificationReason] = Field(default_factory=list)


class InvoiceIntakeRead(BaseModel):
    """Persisted upload intake attempt."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_sha256: str
    original_filename: str
    invoice_id: uuid.UUID | None
    duplicate_of_intake_id: uuid.UUID | None
    intake_status: IntakeStatus
    received_at: datetime


class DuplicateMatchRead(BaseModel):
    """Persisted duplicate match summary."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    invoice_id: uuid.UUID
    candidate_invoice_id: uuid.UUID
    match_type: DuplicateMatchType
    signal_score: Decimal
    reason_code: str
    signals_json: dict[str, Any]
    created_at: datetime
    candidate: "MatchedInvoiceRead | None" = None


class MatchedInvoiceRead(BaseModel):
    """The other invoice in a duplicate or revision match, for side-by-side comparison."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    vendor_name: str | None
    invoice_number: str | None
    invoice_date: date | None
    currency: str | None
    subtotal: Decimal | None
    tax_amount: Decimal | None
    total_amount: Decimal | None
    lifecycle_status: InvoiceLifecycleStatus
    created_at: datetime


class InvoiceReviewCreate(BaseModel):
    """Human review submission payload."""

    reviewer_email: str = Field(..., min_length=3, max_length=320)
    reviewer_name: str = Field(default="Council Reviewer", min_length=1, max_length=255)
    decision: ReviewDecision
    comments: str | None = None


class InvoiceReviewRead(BaseModel):
    """Persisted human review decision."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    invoice_id: uuid.UUID
    reviewer_user_id: uuid.UUID
    decision: ReviewDecision
    comments: str | None
    created_at: datetime


class InvoiceUpdateRequest(BaseModel):
    """Manual correction payload. Only the fields present in the request are changed."""

    vendor_name: str | None = Field(default=None, max_length=255)
    vendor_tax_id: str | None = Field(default=None, max_length=64)
    invoice_number: str | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    subtotal: Decimal | None = None
    tax_amount: Decimal | None = None
    total_amount: Decimal | None = None
    line_items: list[InvoiceLineItemInput] | None = None
    actor_email: str = Field(..., min_length=3, max_length=320)
    reason: str = Field(..., min_length=1)


class InvoiceRead(BaseModel):
    """Summary invoice response."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    supplier_id: uuid.UUID | None
    supplier_name: str | None = None
    vendor_name: str | None = None
    invoice_number: str | None
    invoice_date: date | None
    due_date: date | None
    currency: str | None
    subtotal: Decimal | None
    tax_amount: Decimal | None
    total_amount: Decimal | None
    document_sha256: str
    lifecycle_status: InvoiceLifecycleStatus
    verification_status: InvoiceVerificationStatus
    invoice_group_id: uuid.UUID
    revision_seq: int
    created_at: datetime
    updated_at: datetime


class InvoiceDetailRead(InvoiceRead):
    """Detailed invoice response including line items, reviews, and verification reasons."""

    vendor_tax_id: str | None = None
    extraction_meta: dict[str, Any] = Field(default_factory=dict)
    has_document: bool = False
    line_items: list[InvoiceLineItemRead] = Field(default_factory=list)
    reviews: list[InvoiceReviewRead] = Field(default_factory=list)
    duplicate_matches: list[DuplicateMatchRead] = Field(default_factory=list)
    verification_reasons: list[VerificationReason] = Field(default_factory=list)


class UploadInvoiceResponse(BaseModel):
    """Response returned after uploading and processing an invoice PDF."""

    intake: InvoiceIntakeRead
    invoice: InvoiceDetailRead | None = None
    verification: VerificationResult | None = None
    is_duplicate: bool = False
    message: str
