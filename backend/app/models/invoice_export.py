"""InvoiceExport ORM model."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin
from app.models.enums import ExportStatus

if TYPE_CHECKING:
    from app.models.user import User


class InvoiceExport(UUIDPrimaryKeyMixin, Base):
    """Metadata for a batch invoice export; actual files live in object/file storage."""

    __tablename__ = "invoice_exports"
    __table_args__ = (
        CheckConstraint(
            "record_count >= 0",
            name="ck_invoice_exports_record_count_non_negative",
        ),
    )

    exported_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    export_filename: Mapped[str] = mapped_column(String(512), nullable=False)
    record_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    export_status: Mapped[ExportStatus] = mapped_column(
        SAEnum(
            ExportStatus,
            values_callable=lambda obj: [e.value for e in obj],
            native_enum=False,
            create_constraint=True,
            length=32,
        ),
        nullable=False,
        server_default=ExportStatus.PENDING.value,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )

    exported_by_user: Mapped["User"] = relationship(back_populates="exports")
