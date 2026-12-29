"""InvoiceDuplicateMatch ORM model."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin
from app.models.enums import DuplicateMatchType

if TYPE_CHECKING:
    from app.models.invoice import Invoice


class InvoiceDuplicateMatch(UUIDPrimaryKeyMixin, Base):
    """Detected similarity or duplicate relationship between two invoices."""

    __tablename__ = "invoice_duplicate_matches"
    __table_args__ = (
        CheckConstraint(
            "invoice_id <> candidate_invoice_id",
            name="ck_duplicate_match_no_self_ref",
        ),
        CheckConstraint(
            "signal_score >= 0 AND signal_score <= 1",
            name="ck_duplicate_match_score_range",
        ),
        UniqueConstraint(
            "invoice_id",
            "candidate_invoice_id",
            "match_type",
            name="uq_duplicate_match_pair_type",
        ),
    )

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    candidate_invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    match_type: Mapped[DuplicateMatchType] = mapped_column(
        SAEnum(
            DuplicateMatchType,
            values_callable=lambda obj: [e.value for e in obj],
            native_enum=False,
            create_constraint=True,
            length=32,
        ),
        nullable=False,
        index=True,
    )
    signal_score: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    signals_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    reason_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    invoice: Mapped["Invoice"] = relationship(
        foreign_keys=[invoice_id],
        back_populates="duplicate_matches",
    )
    candidate_invoice: Mapped["Invoice"] = relationship(
        foreign_keys=[candidate_invoice_id],
        back_populates="matched_by_duplicates",
    )
