"""Find repeated and revised invoices, so the same bill is not paid twice."""

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.orm import Session

from app.models.duplicate_match import InvoiceDuplicateMatch
from app.models.enums import DuplicateMatchType, InvoiceLifecycleStatus
from app.models.invoice import Invoice
from app.schemas.invoice import VerificationReason

_DATE_WINDOW_DAYS = 7
_CLOSED = (InvoiceLifecycleStatus.VOID, InvoiceLifecycleStatus.SUPERSEDED)
_COMMITTED = (
    InvoiceLifecycleStatus.APPROVED,
    InvoiceLifecycleStatus.EXPORTED,
    InvoiceLifecycleStatus.PAID,
)
_HANDED_OVER = (InvoiceLifecycleStatus.EXPORTED, InvoiceLifecycleStatus.PAID)


def _signals(invoice: Invoice, other: Invoice) -> dict[str, bool]:
    """Compare two invoices. A missing value never counts as a match."""

    def same(name: str) -> bool:
        value = getattr(invoice, name)
        return value is not None and value == getattr(other, name)

    return {
        "same_supplier": same("supplier_cluster_key"),
        "same_invoice_number": same("normalized_invoice_number"),
        "same_total_and_currency": same("total_amount") and same("currency"),
        "date_within_window": (
            invoice.invoice_date is not None
            and other.invoice_date is not None
            and abs((invoice.invoice_date - other.invoice_date).days) <= _DATE_WINDOW_DAYS
        ),
        "same_line_items": same("line_items_signature"),
    }


_WEIGHTS = {
    "same_supplier": Decimal("0.2"),
    "same_invoice_number": Decimal("0.3"),
    "same_total_and_currency": Decimal("0.25"),
    "date_within_window": Decimal("0.1"),
    "same_line_items": Decimal("0.15"),
}


def _classify(
    invoice: Invoice, other: Invoice, signals: dict[str, bool]
) -> tuple[DuplicateMatchType, VerificationReason] | None:
    label = f"invoice {other.invoice_number or '(no number)'} from {other.vendor_name or 'the same supplier'}"
    amount = f"{other.currency or '?'} {'?' if other.total_amount is None else format(other.total_amount, ',.2f')}"
    state = other.lifecycle_status.value.replace("_", " ")

    if signals["same_supplier"] and signals["same_invoice_number"]:
        totals_known = None not in (invoice.total_amount, other.total_amount)
        if totals_known and not signals["same_total_and_currency"]:
            if other.lifecycle_status in _HANDED_OVER:
                return DuplicateMatchType.REVISED_INVOICE, VerificationReason(
                    code="REV_REVISED_INV",
                    severity="error",
                    message=f"Changes {label} ({amount}), which is already {state}. "
                    "It needs a credit note or adjustment, not a replacement.",
                )
            return DuplicateMatchType.REVISED_INVOICE, VerificationReason(
                code="REV_REVISED_INV",
                severity="warning",
                message=f"Same number as {label}, but that one is for {amount} ({state}). "
                "Compare both versions and approve only the correct one.",
            )
        if signals["same_total_and_currency"] and other.lifecycle_status in _COMMITTED:
            return DuplicateMatchType.CONFIRMED_PAID_DUP, VerificationReason(
                code="ERR_DUP_PAID",
                severity="error",
                message=f"Same supplier, number and total as {label} ({amount}), "
                f"which is already {state}. Paying this would pay the bill twice.",
            )
    elif not (
        # The supplier or the number was read differently, but the rest agrees.
        signals["same_total_and_currency"]
        and (
            signals["same_invoice_number"]
            or (
                signals["same_supplier"]
                and signals["date_within_window"]
                and (
                    signals["same_line_items"]
                    or None in (invoice.normalized_invoice_number, other.normalized_invoice_number)
                )
            )
        )
    ):
        return None

    return DuplicateMatchType.FUZZY_NEAR_DUP, VerificationReason(
        code="REV_POTENTIAL_DUPLICATE",
        severity="warning",
        message=f"Looks like the same bill as {label} ({amount}, {state}), sent as a different file.",
    )


def find_related(db: Session, invoice: Invoice) -> list[Invoice]:
    """Return open or approved invoices that could be the same bill."""
    conditions = []
    if invoice.supplier_cluster_key:
        conditions.append(Invoice.supplier_cluster_key == invoice.supplier_cluster_key)
    if invoice.normalized_invoice_number:
        conditions.append(
            and_(
                Invoice.normalized_invoice_number == invoice.normalized_invoice_number,
                Invoice.total_amount == invoice.total_amount,
            )
        )
    if not conditions:
        return []
    candidates = db.scalars(
        select(Invoice)
        .where(
            Invoice.id != invoice.id,
            Invoice.lifecycle_status.not_in(_CLOSED),
            or_(*conditions),
        )
        .order_by(Invoice.created_at)
    ).all()
    return [c for c in candidates if _classify(invoice, c, _signals(invoice, c))]


def evaluate_duplicates(db: Session, invoice: Invoice) -> list[VerificationReason]:
    """Record every match with its evidence and return the findings."""
    db.execute(delete(InvoiceDuplicateMatch).where(InvoiceDuplicateMatch.invoice_id == invoice.id))
    reasons: list[VerificationReason] = []
    for other in find_related(db, invoice):
        signals: dict[str, Any] = _signals(invoice, other)
        match_type, reason = _classify(invoice, other, signals)
        db.add(
            InvoiceDuplicateMatch(
                invoice_id=invoice.id,
                candidate_invoice_id=other.id,
                match_type=match_type,
                signal_score=sum((_WEIGHTS[k] for k, hit in signals.items() if hit), Decimal("0")),
                signals_json=signals,
                reason_code=reason.code,
            )
        )
        reasons.append(reason)
    db.flush()
    return reasons


def link_revision(db: Session, invoice: Invoice) -> None:
    """Put an invoice in the revision group of the earlier version it changes, if any."""
    earlier = None
    for other in find_related(db, invoice):
        match_type, _ = _classify(invoice, other, _signals(invoice, other))
        if match_type == DuplicateMatchType.REVISED_INVOICE and (
            earlier is None or other.revision_seq > earlier.revision_seq
        ):
            earlier = other

    if earlier is None:
        if invoice.supersedes_invoice_id is not None:
            invoice.invoice_group_id = uuid.uuid4()
            invoice.revision_seq = 1
            invoice.supersedes_invoice_id = None
    elif earlier.invoice_group_id != invoice.invoice_group_id:
        last = db.scalar(
            select(func.max(Invoice.revision_seq)).where(
                Invoice.invoice_group_id == earlier.invoice_group_id
            )
        )
        invoice.invoice_group_id = earlier.invoice_group_id
        invoice.revision_seq = (last or 1) + 1
        invoice.supersedes_invoice_id = earlier.id
    db.flush()
