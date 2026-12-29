"""User ORM model."""

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Enum as SAEnum, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import UserRole

if TYPE_CHECKING:
    from app.models.audit_log import AuditLog
    from app.models.invoice_export import InvoiceExport
    from app.models.invoice_review import InvoiceReview


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """System user participating in invoice review and approval."""

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(
        String(320),
        unique=True,
        nullable=False,
        index=True,
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        SAEnum(
            UserRole,
            values_callable=lambda obj: [e.value for e in obj],
            native_enum=False,
            create_constraint=True,
            length=32,
        ),
        nullable=False,
        index=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("true"),
    )

    audit_logs: Mapped[list["AuditLog"]] = relationship(
        back_populates="actor_user",
        passive_deletes=True,
    )
    reviews: Mapped[list["InvoiceReview"]] = relationship(
        back_populates="reviewer_user",
    )
    exports: Mapped[list["InvoiceExport"]] = relationship(
        back_populates="exported_by_user",
    )
