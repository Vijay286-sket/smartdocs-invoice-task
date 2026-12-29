"""Deterministic invoice verification rules (no LLM, no RAG)."""

import hashlib
import re
from collections.abc import Sequence
from decimal import Decimal

from app.models.enums import InvoiceVerificationStatus, SupplierStatus
from app.models.supplier import Supplier
from app.schemas.invoice import (
    ExtractedInvoiceData,
    InvoiceLineItemInput,
    VerificationReason,
    VerificationResult,
)

_TOLERANCE = Decimal("0.01")


def normalize_invoice_number(invoice_number: str | None) -> str:
    """Normalize an invoice number for indexing and duplicate/revision matching."""
    if not invoice_number:
        return ""
    return re.sub(r"[^A-Za-z0-9]", "", invoice_number).upper()


def compute_line_items_signature(
    line_items: Sequence[InvoiceLineItemInput],
) -> str | None:
    """Compute a deterministic SHA-256 signature over invoice line items."""
    if not line_items:
        return None
    parts = sorted(
        f"{item.description.strip().lower()}|{item.quantity}|{item.unit_price}|{item.line_total}"
        for item in line_items
    )
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


def _amount(value: Decimal | None) -> str:
    if value is None:
        return "not found"
    return f"{value:,.2f}" if value == round(value, 2) else f"{value.normalize():,f}"


def verify_invoice_data(
    data: ExtractedInvoiceData,
    *,
    supplier: Supplier | None = None,
    supplier_identity_mismatch: bool = False,
    supplier_matched_by_name_only: bool = False,
    extra_reasons: Sequence[VerificationReason] = (),
) -> VerificationResult:
    """Run deterministic verification checks and return status + reason codes."""
    reasons: list[VerificationReason] = []

    # 1. Required-field checks
    if not data.vendor_name and supplier is None:
        reasons.append(
            VerificationReason(
                code="REV_MISSING_FIELD",
                severity="error",
                message="Supplier/vendor name is missing from the extracted invoice.",
            )
        )
    if not data.invoice_number:
        reasons.append(
            VerificationReason(
                code="REV_MISSING_FIELD",
                severity="error",
                message="Invoice number is missing.",
            )
        )
    if data.invoice_date is None:
        reasons.append(
            VerificationReason(
                code="REV_MISSING_FIELD",
                severity="error",
                message="Invoice date is missing.",
            )
        )
    if not data.currency:
        reasons.append(
            VerificationReason(
                code="REV_MISSING_FIELD",
                severity="error",
                message="Currency code (e.g., AUD, USD) is missing.",
            )
        )
    if data.total_amount is None:
        reasons.append(
            VerificationReason(
                code="REV_MISSING_FIELD",
                severity="error",
                message="Invoice total amount is missing.",
            )
        )

    for value, label in (
        (data.subtotal, "Subtotal"),
        (data.tax_amount, "Tax amount"),
        (data.line_items or None, "Line items"),
    ):
        if value is None:
            reasons.append(
                VerificationReason(
                    code="REV_MISSING_FIELD",
                    severity="warning",
                    message=f"{label} could not be read, so the totals are not fully checked.",
                )
            )

    # 2. Arithmetic checks (Decimal exactness)
    if (
        data.subtotal is not None
        and data.tax_amount is not None
        and data.total_amount is not None
    ):
        expected_total = data.subtotal + data.tax_amount
        if abs(expected_total - data.total_amount) > _TOLERANCE:
            reasons.append(
                VerificationReason(
                    code="ERR_TOTAL_MISMATCH",
                    severity="error",
                    message=(
                        f"Subtotal ({_amount(data.subtotal)}) + Tax ({_amount(data.tax_amount)}) = "
                        f"{_amount(expected_total)} does not match Total ({_amount(data.total_amount)})."
                    ),
                )
            )

    if data.line_items:
        line_sum = Decimal("0.00")
        for idx, item in enumerate(data.line_items, start=1):
            net = item.quantity * item.unit_price
            # Suppliers print line totals either before or after tax.
            if min(abs(net - item.line_total), abs(net + item.tax_amount - item.line_total)) > _TOLERANCE:
                reasons.append(
                    VerificationReason(
                        code="ERR_TOTAL_MISMATCH",
                        severity="error",
                        message=(
                            f"Line item #{idx} ({item.description}): {item.quantity.normalize():f} x "
                            f"{_amount(item.unit_price)} = {_amount(net)} does not "
                            f"match line total ({_amount(item.line_total)})."
                        ),
                    )
                )
            line_sum += item.line_total

        targets = [t for t in (data.subtotal, data.total_amount) if t is not None]
        if targets and all(abs(line_sum - t) > _TOLERANCE for t in targets):
            reasons.append(
                VerificationReason(
                    code="ERR_TOTAL_MISMATCH",
                    severity="error",
                    message=(
                        f"Sum of line items ({_amount(line_sum)}) matches neither the subtotal "
                        f"({_amount(data.subtotal)}) nor the total ({_amount(data.total_amount)})."
                    ),
                )
            )

    # 3. Supplier validation
    if supplier is None:
        if data.vendor_name:
            reasons.append(
                VerificationReason(
                    code="REV_NEW_SUPPLIER",
                    severity="warning",
                    message=(
                        f"Vendor '{data.vendor_name}' is not matched to an approved "
                        "supplier record; human review required."
                    ),
                )
            )
    elif supplier.status in {SupplierStatus.BLOCKED, SupplierStatus.INACTIVE}:
        reasons.append(
            VerificationReason(
                code="ERR_BLOCKED_SUPPLIER",
                severity="error",
                message=f"Supplier '{supplier.legal_name}' status is '{supplier.status.value}'.",
            )
        )
    elif supplier.status in {SupplierStatus.ON_HOLD, SupplierStatus.PENDING}:
        reasons.append(
            VerificationReason(
                code="REV_SUPPLIER_PENDING",
                severity="warning",
                message=(
                    f"Supplier '{supplier.legal_name}' has status "
                    f"'{supplier.status.value}' and requires review."
                ),
            )
        )

    if supplier is not None and supplier_identity_mismatch:
        reasons.append(
            VerificationReason(
                code="REV_SUPPLIER_MISMATCH",
                severity="warning",
                message=(
                    "Extracted supplier name or tax ID does not fully match "
                    f"master record '{supplier.legal_name}'."
                ),
            )
        )

    if supplier is not None and supplier_matched_by_name_only:
        reasons.append(
            VerificationReason(
                code="REV_SUPPLIER_MISMATCH",
                severity="warning",
                message=(
                    f"Matched to '{supplier.legal_name}' by name only. The invoice shows no tax ID "
                    "to confirm it."
                ),
            )
        )

    if data.is_credit_note or (data.total_amount is not None and data.total_amount < 0):
        reasons.append(
            VerificationReason(
                code="REV_CREDIT_NOTE",
                severity="warning",
                message="This is a credit note, not a bill. Do not pay it as an invoice.",
            )
        )

    reasons.extend(extra_reasons)

    if any(r.severity == "error" for r in reasons):
        status = InvoiceVerificationStatus.INVALID
    elif any(r.severity == "warning" for r in reasons):
        status = InvoiceVerificationStatus.NEEDS_REVIEW
    else:
        status = InvoiceVerificationStatus.PASSED
        reasons.append(
            VerificationReason(
                code="ALL_CHECKS_PASSED",
                severity="info",
                message="All required fields, arithmetic totals, supplier, and duplicate checks passed.",
            )
        )

    return VerificationResult(verification_status=status, reasons=reasons)
