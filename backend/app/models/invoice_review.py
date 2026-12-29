"""InvoiceReview ORM model."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum as SAEnum, ForeignKey, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin
from app.models.enums import ReviewDecision

if TYPE_CHECKING:
    from app.models.invoice import Invoice
    from app.models.user import User


class InvoiceReview(UUIDPrimaryKeyMixin, Base):
    """Human review decision recorded against an invoice.

    Maker-checker separation (preventing a user from approving their own
    material correction) is enforced in the service layer.
    """

    __tablename__ = "invoice_reviews"

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    reviewer_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    decision: Mapped[ReviewDecision] = mapped_column(
        SAEnum(
            ReviewDecision,
            values_callable=lambda obj: [e.value for e in obj],
            native_enum=False,
            create_constraint=True,
            length=32,
        ),
        nullable=False,
        index=True,
    )
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )

    invoice: Mapped["Invoice"] = relationship(back_populates="reviews")
    reviewer_user: Mapped["User"] = relationship(back_populates="reviews")
