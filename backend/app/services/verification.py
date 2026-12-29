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


def verify_invoice_data(
    data: ExtractedInvoiceData,
    *,
    supplier: Supplier | None = None,
    supplier_identity_mismatch: bool = False,
    is_exact_duplicate: bool = False,
) -> VerificationResult:
    """Run deterministic verification checks and return status + reason codes."""
    reasons: list[VerificationReason] = []

    if is_exact_duplicate:
        reasons.append(
            VerificationReason(
                code="ERR_DUP_SUBMISSION",
                severity="error",
                message="Exact SHA-256 file duplicate of a previously uploaded invoice.",
            )
        )

    # 1. Required-field checks
    if not data.vendor_name and supplier is None:
        reasons.append(
            VerificationReason(
                code="REV_MISSING_FIELD",
                severity="error",
                message="Supplier/vendor name is missing from the extracted invoice.",
            )
        )
    if not data.invoice_number or data.invoice_number == "MISSING":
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
    if not data.currency or data.currency == "UNK":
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
                        f"Subtotal ({data.subtotal}) + Tax ({data.tax_amount}) = "
                        f"{expected_total} does not match Total ({data.total_amount})."
                    ),
                )
            )

    if data.line_items:
        line_sum = Decimal("0.00")
        line_tax_sum = Decimal("0.00")
        for idx, item in enumerate(data.line_items, start=1):
            expected_line = item.quantity * item.unit_price + item.tax_amount
            if abs(expected_line - item.line_total) > _TOLERANCE:
                reasons.append(
                    VerificationReason(
                        code="ERR_TOTAL_MISMATCH",
                        severity="error",
                        message=(
                            f"Line item #{idx} ({item.description}): "
                            f"{item.quantity} * {item.unit_price} + {item.tax_amount} = "
                            f"{expected_line} does not match line total ({item.line_total})."
                        ),
                    )
                )
            line_sum += item.line_total
            line_tax_sum += item.tax_amount

        # When line items are tax-exclusive (invoice-level CGST/SGST), line_sum matches subtotal;
        # when line items include tax, line_sum matches total_amount.
        if line_tax_sum == Decimal("0.00") and data.subtotal is not None:
            if abs(line_sum - data.subtotal) > _TOLERANCE:
                reasons.append(
                    VerificationReason(
                        code="ERR_TOTAL_MISMATCH",
                        severity="error",
                        message=(
                            f"Sum of pre-tax line items ({line_sum}) does not match "
                            f"subtotal ({data.subtotal})."
                        ),
                    )
                )
        elif data.total_amount is not None and abs(line_sum - data.total_amount) > _TOLERANCE:
            reasons.append(
                VerificationReason(
                    code="ERR_TOTAL_MISMATCH",
                    severity="error",
                    message=(
                        f"Sum of line items ({line_sum}) does not match "
                        f"invoice total ({data.total_amount})."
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
