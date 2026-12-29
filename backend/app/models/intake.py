"""InvoiceIntake ORM model."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, Enum as SAEnum, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin
from app.models.enums import IntakeStatus

if TYPE_CHECKING:
    from app.models.invoice import Invoice


class InvoiceIntake(UUIDPrimaryKeyMixin, Base):
    """Immutable record of an uploaded document intake attempt."""

    __tablename__ = "invoice_intakes"
    __table_args__ = (
        CheckConstraint(
            "duplicate_of_intake_id IS NULL OR duplicate_of_intake_id <> id",
            name="ck_invoice_intakes_no_self_duplicate",
        ),
    )

    document_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    original_filename: Mapped[str] = mapped_column(String(512), nullable=False)
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    duplicate_of_intake_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invoice_intakes.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    intake_status: Mapped[IntakeStatus] = mapped_column(
        SAEnum(
            IntakeStatus,
            values_callable=lambda obj: [e.value for e in obj],
            native_enum=False,
            create_constraint=True,
            length=32,
        ),
        nullable=False,
        server_default=IntakeStatus.RECEIVED.value,
        index=True,
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )

    invoice: Mapped["Invoice | None"] = relationship(back_populates="intakes")
    duplicate_of_intake: Mapped["InvoiceIntake | None"] = relationship(
        remote_side="InvoiceIntake.id",
    )
