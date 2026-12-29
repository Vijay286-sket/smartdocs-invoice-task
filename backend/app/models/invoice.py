"""Invoice and InvoiceLineItem ORM models."""

import uuid
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import InvoiceLifecycleStatus, InvoiceVerificationStatus

if TYPE_CHECKING:
    from app.models.duplicate_match import InvoiceDuplicateMatch
    from app.models.intake import InvoiceIntake
    from app.models.invoice_review import InvoiceReview
    from app.models.supplier import Supplier


class Invoice(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Extracted and verified invoice record supporting revisions."""

    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint(
            "invoice_group_id",
            "revision_seq",
            name="uq_invoices_group_revision",
        ),
        CheckConstraint(
            "revision_seq >= 1",
            name="ck_invoices_revision_seq_positive",
        ),
        CheckConstraint(
            "supersedes_invoice_id IS NULL OR supersedes_invoice_id <> id",
            name="ck_invoices_no_self_supersede",
        ),
        Index(
            "ix_invoices_supplier_norm_num",
            "supplier_id",
            "normalized_invoice_number",
        ),
    )

    supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # Extracted values are NULL when the invoice did not show them. Never use placeholders.
    vendor_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    vendor_tax_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Keyed hash of the bank details printed on the invoice; the raw value is not stored.
    bank_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    extraction_meta: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    verification_reasons: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    invoice_number: Mapped[str | None] = mapped_column(String(128), nullable=True)
    normalized_invoice_number: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        index=True,
    )
    invoice_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    subtotal: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    tax_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    total_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    document_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    supplier_cluster_key: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        index=True,
    )
    layout_hash: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        index=True,
    )
    line_items_signature: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        index=True,
    )
    lifecycle_status: Mapped[InvoiceLifecycleStatus] = mapped_column(
        SAEnum(
            InvoiceLifecycleStatus,
            values_callable=lambda obj: [e.value for e in obj],
            native_enum=False,
            create_constraint=True,
            length=32,
        ),
        nullable=False,
        server_default=InvoiceLifecycleStatus.DRAFT.value,
        index=True,
    )
    verification_status: Mapped[InvoiceVerificationStatus] = mapped_column(
        SAEnum(
            InvoiceVerificationStatus,
            values_callable=lambda obj: [e.value for e in obj],
            native_enum=False,
            create_constraint=True,
            length=32,
        ),
        nullable=False,
        server_default=InvoiceVerificationStatus.NEEDS_REVIEW.value,
        index=True,
    )
    invoice_group_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
        index=True,
    )
    revision_seq: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default="1",
    )
    supersedes_invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    supplier: Mapped["Supplier | None"] = relationship(back_populates="invoices")
    line_items: Mapped[list["InvoiceLineItem"]] = relationship(
        back_populates="invoice",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    intakes: Mapped[list["InvoiceIntake"]] = relationship(
        back_populates="invoice",
        passive_deletes=True,
    )
    supersedes_invoice: Mapped["Invoice | None"] = relationship(
        remote_side="Invoice.id",
    )
    duplicate_matches: Mapped[list["InvoiceDuplicateMatch"]] = relationship(
        foreign_keys="InvoiceDuplicateMatch.invoice_id",
        back_populates="invoice",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    matched_by_duplicates: Mapped[list["InvoiceDuplicateMatch"]] = relationship(
        foreign_keys="InvoiceDuplicateMatch.candidate_invoice_id",
        back_populates="candidate_invoice",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    reviews: Mapped[list["InvoiceReview"]] = relationship(
        back_populates="invoice",
        passive_deletes=True,
    )


class InvoiceLineItem(UUIDPrimaryKeyMixin, Base):
    """Individual line item belonging to an invoice."""

    __tablename__ = "invoice_line_items"

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)

    invoice: Mapped["Invoice"] = relationship(back_populates="line_items")
