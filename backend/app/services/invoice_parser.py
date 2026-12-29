"""Deterministic structured invoice parser (never invents missing values)."""

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from app.schemas.invoice import ExtractedInvoiceData, InvoiceLineItemInput

_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%Y/%m/%d",
    "%d %B %Y",
    "%d %b %Y",
)
_CURRENCY_RE = re.compile(r"\b(INR|AUD|USD|GBP|EUR|NZD|CAD)\b", re.IGNORECASE)
_DECIMAL_RE = re.compile(r"[-+]?(?:INR|AUD|USD|GBP|EUR|NZD|CAD|\$|₹)?\s*([0-9][0-9,]*\.?[0-9]*)", re.I)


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
    cleaned = raw.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    # Try first token for single-token formats with trailing text
    first_token = cleaned.split()[0]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(first_token, fmt).date()
        except ValueError:
            continue
    return None


_KNOWN_HEADERS = {
    "INVOICE NUMBER",
    "INVOICE DATE",
    "DUE DATE",
    "PURCHASE ORDER",
    "PAYMENT TERMS",
    "CURRENCY",
    "SUBTOTAL",
    "GRAND TOTAL",
}


def _extract_labeled_value(text: str, labels: tuple[str, ...]) -> str | None:
    """Extract a value on the same line OR on the immediately following line."""
    joined = "|".join(re.escape(lbl) for lbl in labels)
    # Same-line match first (require :/#/- or whitespace followed by non-header value)
    same_line = re.compile(
        rf"^(?:{joined})\s*[:#\-]?\s+(.+)$",
        re.IGNORECASE | re.MULTILINE,
    )
    match = same_line.search(text)
    if match:
        val = match.group(1).strip()
        if val and val.upper() not in _KNOWN_HEADERS and not any(
            val.upper().startswith(h) for h in _KNOWN_HEADERS
        ):
            return val

    # Next-line match (common in stacked card layouts like INVOICE NUMBER\nNS-2026-014)
    next_line = re.compile(
        rf"^(?:{joined})\s*[:#\-]?\s*\r?\n\s*([^\r\n]+)$",
        re.IGNORECASE | re.MULTILINE,
    )
    match2 = next_line.search(text)
    if match2:
        val = match2.group(1).strip()
        if val and val.upper() not in _KNOWN_HEADERS:
            return val
    return None


def _extract_gstin_or_tax_id(text: str) -> str | None:
    """Extract tax registration / GSTIN value, stripping parenthetical notes."""
    raw = _extract_labeled_value(
        text, ("GSTIN", "Tax Registration Number", "Tax ID", "ABN", "VAT", "GST")
    )
    if not raw:
        return None
    # Strip trailing parenthetical notes like "(synthetic test identifier)"
    cleaned = re.sub(r"\s*\([^)]*\)\s*$", "", raw).strip()
    return cleaned or None


def _extract_vendor_name(text: str) -> str | None:
    """Extract supplier/vendor name from explicit labels or header/signature lines."""
    for lbl in ("Vendor Name", "Supplier Name", "Vendor", "Supplier", "From"):
        m = re.search(
            rf"^{re.escape(lbl)}\s*[:#\-]\s*(.+)$",
            text,
            re.IGNORECASE | re.MULTILINE,
        )
        if m and m.group(1).strip():
            return m.group(1).strip()

    # Fallback: first line if it looks like a company name (contains Ltd/Inc/Pty/LLC/Co)
    for line in text.splitlines()[:5]:
        s = line.strip()
        if re.search(r"\b(?:LTD|LIMITED|INC|PTY|LLC|CORP|CO)\b\.?$", s, re.I):
            return s

    # Look for "For <COMPANY NAME>" signature line
    for_match = re.search(r"^For\s+([A-Z][A-Za-z0-9 &.,\-]+)$", text, re.MULTILINE)
    if for_match:
        return for_match.group(1).strip()

    return None


def _extract_tax_amount(text: str) -> Decimal | None:
    """Extract total tax, summing CGST + SGST lines if present."""
    cgst = _parse_decimal(_extract_labeled_value(text, ("CGST @ 9%", "CGST")))
    sgst = _parse_decimal(_extract_labeled_value(text, ("SGST @ 9%", "SGST")))
    if cgst is not None and sgst is not None:
        return cgst + sgst
    if cgst is not None:
        return cgst
    if sgst is not None:
        return sgst

    return _parse_decimal(
        _extract_labeled_value(text, ("Tax Amount", "Total Tax", "Tax", "GST", "VAT"))
    )


def _extract_line_items_from_tables(
    tables: list[list[list[str]]],
) -> list[InvoiceLineItemInput]:
    """Extract line items from structured tables (PyMuPDF or pdfplumber)."""
    items: list[InvoiceLineItemInput] = []
    for table in tables:
        for row in table:
            cells = [c.strip() for c in row if c is not None]
            if len(cells) < 4:
                continue
            joined_lower = " ".join(cells).lower()
            if "description" in joined_lower and ("qty" in joined_lower or "unit price" in joined_lower):
                continue

            # Format A: [#, Description, HSN/SAC, Qty, Unit Price, Line Total]
            if len(cells) >= 6 and cells[0].isdigit():
                desc = cells[1]
                qty = _parse_decimal(cells[3])
                unit_price = _parse_decimal(cells[4])
                line_total = _parse_decimal(cells[5])
                if desc and None not in (qty, unit_price, line_total):
                    items.append(
                        InvoiceLineItemInput(
                            description=desc,
                            quantity=qty,
                            unit_price=unit_price,
                            tax_amount=Decimal("0.00"),
                            line_total=line_total,
                        )
                    )
                    continue

            # Format B: [Description, Qty, Unit Price, Tax, Line Total]
            if len(cells) == 5:
                desc = cells[0]
                qty = _parse_decimal(cells[1])
                unit_price = _parse_decimal(cells[2])
                tax_amt = _parse_decimal(cells[3])
                line_total = _parse_decimal(cells[4])
                if desc and None not in (qty, unit_price, tax_amt, line_total):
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


def _extract_line_items(
    text: str,
    tables: list[list[list[str]]] | None = None,
) -> list[InvoiceLineItemInput]:
    """Extract line items from structured tables or text patterns."""
    if tables:
        table_items = _extract_line_items_from_tables(tables)
        if table_items:
            return table_items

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

    # Pattern 2: Numbered invoice row:
    # 1 A4 Copier Paper - 75 GSM, 500 sheets per ream 4802 20 reams 285.00 5,700.00
    numbered_re = re.compile(
        r"^\s*\d+\s+(.+?)\s+\d{4,8}\s+([0-9.,]+)\s*(?:reams|units|pcs|ea|hrs)?\s+([0-9,]+\.[0-9]{2})\s+([0-9,]+\.[0-9]{2})\s*$",
        re.IGNORECASE | re.MULTILINE,
    )
    for m in numbered_re.finditer(text):
        desc = m.group(1).strip()
        qty = _parse_decimal(m.group(2))
        unit_price = _parse_decimal(m.group(3))
        line_total = _parse_decimal(m.group(4))
        if None not in (qty, unit_price, line_total):
            items.append(
                InvoiceLineItemInput(
                    description=desc,
                    quantity=qty,
                    unit_price=unit_price,
                    tax_amount=Decimal("0.00"),
                    line_total=line_total,
                )
            )
    if items:
        return items

    # Pattern 3: Space/tab-separated: Description   Qty   UnitPrice   Tax   Total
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


def parse_invoice_text(
    text: str,
    layout_hash: str | None = None,
    *,
    tables: list[list[list[str]]] | None = None,
) -> ExtractedInvoiceData:
    """Deterministically parse invoice fields from extracted PDF text/tables.

    Missing or ambiguous fields are left as None rather than guessed.
    """
    notes: list[str] = []

    vendor_name = _extract_vendor_name(text)
    vendor_tax_id = _extract_gstin_or_tax_id(text)
    supplier_code = _extract_labeled_value(
        text, ("Supplier Code", "Vendor Code", "Supplier ID")
    )
    invoice_number = _extract_labeled_value(
        text, ("Invoice Number", "Invoice No", "Invoice #", "Inv No")
    )
    if invoice_number is None and re.search(r"INVOICE\s+NUMBER", text, re.I):
        m_inv = re.search(r"\b([A-Z]{2,5}-\d{4}-\d{2,6})\b", text)
        if m_inv:
            invoice_number = m_inv.group(1)

    invoice_date = _parse_date(_extract_labeled_value(text, ("Invoice Date", "Date")))
    due_date = _parse_date(_extract_labeled_value(text, ("Due Date", "Payment Due")))

    # Fallback for multi-column card layouts where dates appear on a shared line or stacked block
    if invoice_date is None or due_date is None:
        long_dates = re.findall(
            r"\b\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{4}\b",
            text,
            re.IGNORECASE,
        )
        if invoice_date is None and len(long_dates) >= 1:
            invoice_date = _parse_date(long_dates[0])
        if due_date is None and len(long_dates) >= 2:
            due_date = _parse_date(long_dates[1])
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
    if currency is None and "₹" in text:
        currency = "INR"

    subtotal = _parse_decimal(_extract_labeled_value(text, ("Subtotal", "Sub Total")))
    tax_amount = _extract_tax_amount(text)
    total_amount = _parse_decimal(
        _extract_labeled_value(
            text, ("Grand Total", "Total Amount", "Amount Due", "Total Due", "Total")
        )
    )

    line_items = _extract_line_items(text, tables=tables)
    if not line_items:
        notes.append("No structured line items matched deterministic table patterns.")

    return ExtractedInvoiceData(
        vendor_name=vendor_name,
        vendor_tax_id=vendor_tax_id,
        supplier_code=supplier_code,
        invoice_number=invoice_number,
        invoice_date=invoice_date,
        due_date=due_date,
        currency=currency,
        subtotal=subtotal,
        tax_amount=tax_amount,
        total_amount=total_amount,
        line_items=line_items,
        layout_hash=layout_hash,
        raw_text_preview=text[:1000],
        extraction_notes=notes,
    )
