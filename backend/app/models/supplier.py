"""Supplier ORM model."""

from typing import TYPE_CHECKING, Any

from sqlalchemy import Enum as SAEnum, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import SupplierStatus

if TYPE_CHECKING:
    from app.models.invoice import Invoice


class Supplier(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Approved Supplier Master record (separate from invoice records)."""

    __tablename__ = "suppliers"

    legal_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    normalized_name: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        index=True,
    )
    tax_registration_number: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        index=True,
    )
    supplier_code: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
        index=True,
    )
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    # Protected banking metadata: must store envelope-encrypted / tokenized values
    # rather than raw plaintext bank details, must never be used as supplier
    # identity, and must never be exposed in standard API responses or logs.
    approved_bank_details: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    status: Mapped[SupplierStatus] = mapped_column(
        SAEnum(
            SupplierStatus,
            values_callable=lambda obj: [e.value for e in obj],
            native_enum=False,
            create_constraint=True,
            length=32,
        ),
        nullable=False,
        server_default=SupplierStatus.ACTIVE.value,
        index=True,
    )

    invoices: Mapped[list["Invoice"]] = relationship(
        back_populates="supplier",
        passive_deletes=True,
    )
