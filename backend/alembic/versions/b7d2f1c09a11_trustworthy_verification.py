"""Store missing values as NULL, persist findings and source documents.

Revision ID: b7d2f1c09a11
Revises: 4496743ebf51
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b7d2f1c09a11"
down_revision: str | Sequence[str] | None = "4496743ebf51"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NULLABLE = {
    "invoice_number": sa.String(128),
    "normalized_invoice_number": sa.String(128),
    "invoice_date": sa.Date(),
    "currency": sa.String(3),
    "subtotal": sa.Numeric(18, 4),
    "tax_amount": sa.Numeric(18, 4),
    "total_amount": sa.Numeric(18, 4),
}


def upgrade() -> None:
    """Apply migration."""
    for name, column_type in _NULLABLE.items():
        op.alter_column("invoices", name, existing_type=column_type, nullable=True)
    op.add_column("invoices", sa.Column("vendor_name", sa.String(255), nullable=True))
    op.add_column("invoices", sa.Column("vendor_tax_id", sa.String(64), nullable=True))
    op.add_column("invoices", sa.Column("bank_fingerprint", sa.String(64), nullable=True))
    op.add_column(
        "invoices",
        sa.Column(
            "extraction_meta",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "invoices",
        sa.Column(
            "verification_reasons",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.create_table(
        "invoice_documents",
        sa.Column("sha256", sa.String(64), primary_key=True),
        sa.Column("media_type", sa.String(64), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    # Older rows used placeholder values for data that was never on the invoice.
    op.execute(
        "UPDATE invoices SET invoice_number = NULL, normalized_invoice_number = NULL "
        "WHERE invoice_number = 'MISSING'"
    )
    op.execute("UPDATE invoices SET currency = NULL WHERE currency = 'UNK'")
    # They were also checked by weaker rules, so none may keep a "passed" result.
    op.execute(
        """
        UPDATE invoices SET
            verification_status = CASE WHEN verification_status = 'passed'
                THEN 'needs_review' ELSE verification_status END,
            extraction_meta = '{"legacy": true}'::jsonb,
            verification_reasons = '[{"code": "REV_LEGACY_RECORD", "severity": "warning",
              "message": "Processed by an earlier version with weaker checks. Compare every field with the original invoice."}]'::jsonb
        """
    )


def downgrade() -> None:
    """Revert migration. Rows with missing values get the old placeholders back."""
    op.drop_table("invoice_documents")
    for name in (
        "verification_reasons",
        "extraction_meta",
        "bank_fingerprint",
        "vendor_tax_id",
        "vendor_name",
    ):
        op.drop_column("invoices", name)
    op.execute(
        """
        UPDATE invoices SET
            invoice_number = COALESCE(invoice_number, 'MISSING'),
            normalized_invoice_number = COALESCE(normalized_invoice_number, 'MISSING'),
            invoice_date = COALESCE(invoice_date, created_at::date),
            currency = COALESCE(currency, 'UNK'),
            subtotal = COALESCE(subtotal, 0),
            tax_amount = COALESCE(tax_amount, 0),
            total_amount = COALESCE(total_amount, 0)
        """
    )
    for name, column_type in _NULLABLE.items():
        op.alter_column("invoices", name, existing_type=column_type, nullable=False)
