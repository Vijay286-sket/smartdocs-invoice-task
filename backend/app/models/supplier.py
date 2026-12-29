"""Supplier ORM model."""

from typing import TYPE_CHECKING, Any

from sqlalchemy import Enum as SAEnum, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import SupplierStatus

if TYPE_CHECKING:
    from app.models.invoice import Invoice


class Supplier(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """City council vendor/supplier master record."""

    __tablename__ = "suppliers"

    legal_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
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
