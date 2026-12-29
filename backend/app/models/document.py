"""InvoiceDocument ORM model: the original uploaded file."""

from datetime import datetime

from sqlalchemy import DateTime, LargeBinary, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class InvoiceDocument(Base):
    """Original bytes of an upload, keyed by hash.

    Kept in PostgreSQL because free hosting wipes the local disk on every restart.
    """

    __tablename__ = "invoice_documents"

    sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    media_type: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
