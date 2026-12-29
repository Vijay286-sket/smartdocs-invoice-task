"""Deterministic structured invoice parser (never invents missing values)."""

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from app.schemas.invoice import ExtractedInvoiceData, InvoiceLineItemInput

_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d")
_CURRENCY_RE = re.compile(r"\b(AUD|USD|GBP|EUR|NZD|CAD)\b", re.IGNORECASE)
_DECIMAL_RE = re.compile(r"[-+]?\$?\s*([0-9][0-9,]*\.?[0-9]*)")


def _parse_decimal(raw: str | None) -> Decimal | None:
    """Parse a currency/number string into Decimal without using floats."""
    if not raw:
        return None
    match = _DECIMAL_RE.search(raw.strip())
    if not match:
        return None
    cleaned = match.group(1).replace(",", "")
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def _parse_date(raw: str | None) -> date | None:
    """Parse a date string using supported deterministic formats."""
    if not raw:
        return None
    candidate = raw.strip().split()[0]
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(candidate, fmt).date()
        except ValueError:
            continue
    return None


def _extract_labeled_value(text: str, labels: tuple[str, ...]) -> str | None:
    """Extract the value following any of the given field labels on a line."""
    joined = "|".join(re.escape(lbl) for lbl in labels)
    pattern = re.compile(
        rf"^(?:{joined})\s*[:#\-]?\s*(.+)$",
        re.IGNORECASE | re.MULTILINE,
    )
    match = pattern.search(text)
    if not match:
        return None
    val = match.group(1).strip()
    return val or None


def _extract_line_items(text: str) -> list[InvoiceLineItemInput]:
    """Extract line items from pipe-delimited or whitespace-delimited table rows."""
    items: list[InvoiceLineItemInput] = []
    # Pattern 1: Pipe-delimited: Description | Qty | Unit Price | Tax | Line Total
    pipe_re = re.compile(
        r"^\s*([^|\n]+?)\s*\|\s*([0-9.,]+)\s*\|\s*\$?([0-9.,]+)\s*\|\s*\$?([0-9.,]+)\s*\|\s*\$?([0-9.,]+)\s*$",
        re.MULTILINE,
    )
    for m in pipe_re.finditer(text):
        desc = m.group(1).strip()
        if desc.lower() in {"description", "item", "service"}:
            continue
        qty = _parse_decimal(m.group(2))
        unit_price = _parse_decimal(m.group(3))
        tax_amt = _parse_decimal(m.group(4))
        line_total = _parse_decimal(m.group(5))
        if None not in (qty, unit_price, tax_amt, line_total):
            items.append(
                InvoiceLineItemInput(
                    description=desc,
                    quantity=qty,
                    unit_price=unit_price,
                    tax_amount=tax_amt,
                    line_total=line_total,
                )
            )

    if items:
        return items

    # Pattern 2: Space/tab-separated: Description   Qty   UnitPrice   Tax   Total
    space_re = re.compile(
        r"^\s*([A-Za-z][A-Za-z0-9 ,./\-()]{2,}?)\s{2,}([0-9]+(?:\.[0-9]+)?)\s+\$?([0-9,]+\.[0-9]{2})\s+\$?([0-9,]+\.[0-9]{2})\s+\$?([0-9,]+\.[0-9]{2})\s*$",
        re.MULTILINE,
    )
    for m in space_re.finditer(text):
        desc = m.group(1).strip()
        qty = _parse_decimal(m.group(2))
        unit_price = _parse_decimal(m.group(3))
        tax_amt = _parse_decimal(m.group(4))
        line_total = _parse_decimal(m.group(5))
        if None not in (qty, unit_price, tax_amt, line_total):
            items.append(
                InvoiceLineItemInput(
                    description=desc,
                    quantity=qty,
                    unit_price=unit_price,
                    tax_amount=tax_amt,
                    line_total=line_total,
                )
            )

    return items


def parse_invoice_text(text: str, layout_hash: str | None = None) -> ExtractedInvoiceData:
    """Deterministically parse invoice fields from extracted PDF text.

    Missing or ambiguous fields are left as None rather than guessed.
    """
    notes: list[str] = []

    vendor_name = _extract_labeled_value(
        text, ("Vendor Name", "Supplier Name", "Vendor", "Supplier", "From")
    )
    vendor_tax_id = _extract_labeled_value(
        text, ("Tax Registration Number", "Tax ID", "ABN", "VAT", "GST")
    )
    supplier_code = _extract_labeled_value(
        text, ("Supplier Code", "Vendor Code", "Supplier ID")
    )
    invoice_number = _extract_labeled_value(
        text, ("Invoice Number", "Invoice No", "Invoice #", "Inv No")
    )
    invoice_date_raw = _extract_labeled_value(text, ("Invoice Date", "Date"))
    due_date_raw = _extract_labeled_value(text, ("Due Date", "Payment Due"))
    currency_raw = _extract_labeled_value(text, ("Currency",))

    currency: str | None = None
    if currency_raw:
        m = _CURRENCY_RE.search(currency_raw)
        if m:
            currency = m.group(1).upper()
    if currency is None:
        m = _CURRENCY_RE.search(text)
        if m:
            currency = m.group(1).upper()

    subtotal = _parse_decimal(_extract_labeled_value(text, ("Subtotal", "Sub Total")))
    tax_amount = _parse_decimal(
        _extract_labeled_value(text, ("Tax Amount", "Total Tax", "Tax", "GST", "VAT"))
    )
    total_amount = _parse_decimal(
        _extract_labeled_value(text, ("Total Amount", "Amount Due", "Total Due", "Total"))
    )

    line_items = _extract_line_items(text)
    if not line_items:
        notes.append("No structured line items matched deterministic table patterns.")

    return ExtractedInvoiceData(
        vendor_name=vendor_name,
        vendor_tax_id=vendor_tax_id,
        supplier_code=supplier_code,
        invoice_number=invoice_number,
        invoice_date=_parse_date(invoice_date_raw),
        due_date=_parse_date(due_date_raw),
        currency=currency,
        subtotal=subtotal,
        tax_amount=tax_amount,
        total_amount=total_amount,
        line_items=line_items,
        layout_hash=layout_hash,
        raw_text_preview=text[:1000],
        extraction_notes=notes,
    )
