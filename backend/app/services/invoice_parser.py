"""Deterministic invoice parser. A value that cannot be read stays None; it is never guessed."""

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from app.schemas.invoice import ExtractedInvoiceData, InvoiceLineItemInput

# --- Numbers -----------------------------------------------------------------

_CODES = "INR|AUD|USD|GBP|EUR|NZD|CAD"
_NUMBER = r"\d[\d,.]*\d|\d"
_MONEY_AT_END = re.compile(
    rf"(?P<neg>[-(]\s*)?(?:(?:{_CODES}|Rs\.?|(?:A|AU|US|NZ|C)?\$|₹|£|€)\s*)?(?P<neg2>-\s*)?"
    rf"(?P<num>{_NUMBER})\s*\)?\s*(?:{_CODES}|CR)?\s*$",
    re.IGNORECASE,
)


def _to_decimal(number: str) -> Decimal | None:
    """Convert '1,234.50' or European '1.234,50' to Decimal."""
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d{2}|\d+,\d{2}", number):
        number = number.replace(".", "").replace(",", ".")
    try:
        return Decimal(number.replace(",", ""))
    except InvalidOperation:
        return None


def _parse_decimal(raw: str | None) -> Decimal | None:
    """Read the first number in a cell, e.g. '20 reams' -> 20, '-$5.00' -> -5.00."""
    match = re.search(_NUMBER, raw or "")
    if not match:
        return None
    value = _to_decimal(match.group(0))
    prefix = raw[: match.start()]
    return -value if value is not None and ("-" in prefix or "(" in prefix) else value


def _money_at_end(line: str) -> Decimal | None:
    """Read an amount that ends the line. '9%' is a rate, not an amount."""
    match = _MONEY_AT_END.search(line.strip())
    if not match:
        return None
    value = _to_decimal(match.group("num"))
    negative = match.group("neg") or match.group("neg2")
    return -value if value is not None and negative else value


def _is_amount_only(line: str) -> bool:
    """True for a line holding just an amount. Bare integers may be row numbers or quantities."""
    match = _MONEY_AT_END.match(line.strip())
    return bool(match) and bool(re.search(r"[.,$₹£€]|[A-Za-z]{2}", line))


# --- Dates -------------------------------------------------------------------

_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?"
_DATE_RE = re.compile(
    rf"\b(?:\d{{4}}[-/]\d{{1,2}}[-/]\d{{1,2}}|\d{{1,2}}[-/.]\d{{1,2}}[-/.]\d{{2,4}}"
    rf"|\d{{1,2}}(?:st|nd|rd|th)?[ -]{_MONTH},?[ -]\d{{2,4}}|{_MONTH} \d{{1,2}}(?:st|nd|rd|th)?,? \d{{4}})\b",
    re.IGNORECASE,
)


def _parse_date(raw: str | None) -> date | None:
    """Parse the first date in the text. Numeric dates are day-first."""
    match = _DATE_RE.search(raw or "")
    if not match:
        return None
    cleaned = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", match.group(0), flags=re.I)
    cleaned = re.sub(r"[-/., ]+", " ", cleaned).strip()
    # Shorten month names to three letters ("Sept" and "December" both work).
    cleaned = re.sub(r"([A-Za-z]{3})[a-z]*", r"\1", cleaned)
    for fmt in ("%Y %m %d", "%d %m %Y", "%d %m %y", "%d %b %Y", "%d %b %y", "%b %d %Y"):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


# --- Labelled values ---------------------------------------------------------

_LABEL_WORDS = re.compile(
    r"^(?:invoice\s*(?:number|no|date|#)|due date|date|purchase order|po number|payment terms|"
    r"currency|sub\s*-?total|grand total|total|bill to|ship to|tax|gst|vat|amount due|terms)\b[\s.:#]*",
    re.IGNORECASE,
)


def _pair_stacked_labels(lines: list[str]) -> list[str]:
    """Turn 'label, label, value, value' (common in OCR output) into 'label: value' lines."""
    result: list[str] = []
    i = 0
    while i < len(lines):
        count = 0
        while i + count < len(lines) and _LABEL_WORDS.fullmatch(lines[i + count]):
            count += 1
        values = lines[i + count : i + 2 * count]
        if count >= 2 and len(values) == count and not any(_LABEL_WORDS.match(v) for v in values):
            result.extend(f"{lines[i + k]}: {values[k]}" for k in range(count))
            i += 2 * count
        else:
            result.append(lines[i])
            i += 1
    return result


def _values_after(lines: list[str], label: str) -> list[str]:
    """Return text after a label at line start, on the same line or the next one."""
    found: list[str] = []
    pattern = re.compile(rf"^(?:{label})(?![A-Za-z])\s*[.:#\-]*\s*(.*)$", re.IGNORECASE)
    for i, line in enumerate(lines):
        match = pattern.match(line)
        if not match:
            continue
        value = match.group(1).strip()
        if not value and i + 1 < len(lines) and not _LABEL_WORDS.match(lines[i + 1]):
            value = lines[i + 1]
        if value and not _LABEL_WORDS.fullmatch(value):
            found.append(value)
    return found


def _first(values: list[str]) -> str | None:
    return values[0] if values else None


def _extract_invoice_number(lines: list[str]) -> str | None:
    label = r"(?:tax\s+)?(?:invoice|inv|credit note)\s*(?:number|num|no|#|id|ref(?:erence)?)|bill no"
    for value in _values_after(lines, label):
        token = re.split(r"\s{2,}|\s+(?=(?:date|dated|due)\b)|\|", value, flags=re.I)[0].strip()
        if re.search(r"\d", token) and len(token) <= 40 and not _DATE_RE.fullmatch(token):
            return token
    # Card layouts read the labels first and the values later.
    text = "\n".join(lines)
    if re.search(r"invoice\s+(?:number|no)", text, re.I):
        codes = set(re.findall(r"\b[A-Z]{2,5}-\d{4}-\d{2,6}\b", text))
        if len(codes) == 1:
            return codes.pop()
    return None


def _extract_dates(lines: list[str]) -> tuple[date | None, date | None]:
    issued = next(
        filter(None, map(_parse_date, _values_after(
            lines, r"(?:invoice|issue|tax|bill)\s+date|date\s+of\s+issue|date issued|dated?|issued"
        ))),
        None,
    )
    due = next(
        filter(None, map(_parse_date, _values_after(
            lines, r"(?:payment\s+)?due(?:\s+(?:date|by|on))?|payment\s+due|pay\s+by"
        ))),
        None,
    )
    if issued is None and due is None:
        # Both labels in one block, then both dates: only safe with exactly two dates in order.
        text = "\n".join(lines)
        dates = [_parse_date(m.group(0)) for m in _DATE_RE.finditer(text)]
        if (
            re.search(r"invoice\s+date", text, re.I)
            and re.search(r"due\s+date", text, re.I)
            and len(dates) == 2
            and None not in dates
            and dates[0] <= dates[1]
        ):
            return dates[0], dates[1]
    return issued, due


_COMPANY_END = re.compile(
    r"\b(?:LTD|LIMITED|INC|INCORPORATED|PTY|LLC|LLP|PLC|CORP|CORPORATION|CO|COMPANY|GMBH)\.?$", re.I
)


def _extract_vendor_name(lines: list[str]) -> str | None:
    for i, line in enumerate(lines):
        match = re.match(
            r"^(?:vendor name|supplier name|vendor|supplier|from|seller)\s*[:#]\s*(.*)$", line, re.I
        )
        if match:
            value = match.group(1).strip() or (lines[i + 1] if i + 1 < len(lines) else "")
            if value:
                return value

    for i, line in enumerate(lines[:12]):
        if re.match(r"^(?:bill|ship|sold|invoice)(?:ed)?\s+to\b|^customer|^client|^attention", line, re.I):
            break  # Names after this belong to the buyer.
        candidate = re.split(r"\s+(?:ABN|GSTIN|VAT)\b", line)[0].strip()
        if _COMPANY_END.search(candidate):
            return candidate

    for line in lines:
        match = re.match(r"^For\s+([A-Z][A-Za-z0-9 &.,\-]+)$", line)
        if match and _COMPANY_END.search(match.group(1)):
            return match.group(1).strip()
    return None


def _extract_tax_id(lines: list[str]) -> str | None:
    text = "\n".join(lines)
    match = re.search(
        r"\b(?:GSTIN|ABN|Tax\s+Registration\s+(?:Number|No)|Tax\s+ID|"
        r"(?:VAT|GST)\s*(?:Reg(?:istration)?)?\s*(?:Number|No|ID)?)\b"
        r"[ .:#]*([A-Z0-9][A-Z0-9 \-]{6,24})",
        text,
    )
    if not match:
        return None
    value = re.split(r"\s{2,}", match.group(1))[0].strip(" -")
    return value if len(re.findall(r"\d", value)) >= 5 else None


def _extract_currency(lines: list[str]) -> str | None:
    text = "\n".join(lines)
    labelled = re.search(rf"\b({_CODES})\b", _first(_values_after(lines, "currency")) or "", re.I)
    if labelled:
        return labelled.group(1).upper()
    found = set(re.findall(rf"\b(?:{_CODES})\b", text))
    for symbol, code in (
        (r"₹", "INR"), (r"£", "GBP"), (r"€", "EUR"),
        (r"\bAU?\$", "AUD"), (r"\bUS\$", "USD"), (r"\bNZ\$", "NZD"),
    ):
        if re.search(symbol, text):
            found.add(code)
    # A bare "$" could be several currencies, and two codes are ambiguous: leave both to a person.
    return found.pop() if len(found) == 1 else None


_SUBTOTAL = re.compile(
    r"^(?:sub\s*-?\s*total|net\s+(?:amount|total)|taxable\s+(?:value|amount)|amount\s+before\s+tax|"
    r"total\s*\(?\s*(?:ex|excl|excluding|before|net of)\b)", re.I
)
_TAX_TOTAL = re.compile(r"^(?:total\s+(?:tax|gst|vat)|tax\s+(?:amount|total))\b", re.I)
_TAX = re.compile(
    r"^(?:cgst|sgst|igst|gst|vat|sales\s+tax|tax)\b(?!\s*(?:invoice|id|reg|no|number|date))", re.I
)
_TOTAL_STRONG = re.compile(
    r"^(?:grand\s+total|(?:total\s+)?(?:amount|balance)\s+(?:due|payable)|total\s+(?:due|payable)|"
    r"invoice\s+total|total\s+amount|total\s*\(?\s*(?:inc|incl|including)\b)", re.I
)
_TOTAL = re.compile(r"^total\b", re.I)


def _extract_amounts(lines: list[str]) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
    """Return (subtotal, tax, total) from labelled summary lines."""
    subtotal = tax_total = strong = weak = None
    tax_parts: dict[str, Decimal] = {}
    for i, line in enumerate(lines):
        kind = next(
            (k for k, rx in (
                ("sub", _SUBTOTAL), ("tax_total", _TAX_TOTAL), ("tax", _TAX),
                ("strong", _TOTAL_STRONG), ("weak", _TOTAL),
            ) if rx.match(line)),
            None,
        )
        if kind is None:
            continue
        value = _money_at_end(line)
        if value is None and i + 1 < len(lines) and _is_amount_only(lines[i + 1]):
            value = _money_at_end(lines[i + 1])
        if value is None:
            continue
        if kind == "sub":
            subtotal = value if subtotal is None else subtotal
        elif kind == "tax_total":
            tax_total = value if tax_total is None else tax_total
        elif kind == "tax":
            # Keyed by label so that CGST + SGST add up but a repeated line does not.
            tax_parts.setdefault(re.sub(r"[^a-z%]|(?<=\d)\s", "", line.lower()) + _rate(line), value)
        elif kind == "strong":
            strong = value  # The last one wins: running totals come before the final total.
        else:
            weak = value
    tax = tax_total if tax_total is not None else (sum(tax_parts.values()) if tax_parts else None)
    return subtotal, tax, strong if strong is not None else weak


def _rate(line: str) -> str:
    match = re.search(r"(\d+(?:\.\d+)?)\s*%", line)
    return match.group(1) if match else ""


def _extract_bank(text: str) -> tuple[str | None, str | None]:
    """Return (account, routing code) as printed. Used only for a keyed-hash comparison."""
    account = None
    for match in re.finditer(
        r"\b(?:IBAN|(?:bank\s+)?(?:account|acct|a/c)(?:\s*(?:number|no))?)\b[ .:#]*([0-9A-Zx*][0-9A-Zx* \-]{3,40})",
        text, re.IGNORECASE,
    ):
        value = re.split(r"\b(?:BSB|IFSC|SWIFT|BIC|SORT)\b", match.group(1), flags=re.I)[0]
        cleaned = re.sub(r"[^0-9A-Z]|X", "", value.upper())
        if len(re.findall(r"\d", cleaned)) >= 4:
            account = cleaned
            break
    routing = re.search(
        r"\b(?:IFSC|BSB|SWIFT|BIC|sort\s+code)(?:\s+code)?\b[ .:#]*([0-9A-Z][0-9A-Z \-]{4,12})", text, re.I
    )
    code = None
    if routing:
        value = re.split(r"\s{2,}|\s+(?=A(?:CC|/C))", routing.group(1), flags=re.I)[0]
        code = re.sub(r"[^0-9A-Z]", "", value.upper())
    return account, code


# --- Line items --------------------------------------------------------------

def _item(desc: str, qty, price, tax, total) -> InvoiceLineItemInput | None:
    values = [_parse_decimal(v) for v in (qty, price, total)]
    tax_value = _parse_decimal(tax) if tax is not None else Decimal("0.00")
    if not desc or None in values or tax_value is None or not re.search(r"[A-Za-z]", desc):
        return None
    if _SUBTOTAL.match(desc) or _TOTAL.match(desc):
        return None
    return InvoiceLineItemInput(
        description=" ".join(desc.split()),
        quantity=values[0], unit_price=values[1], tax_amount=tax_value, line_total=values[2],
    )


def _header_columns(cells: list[str]) -> dict[str, int] | None:
    """Map a table header row to column positions, or None if it is not a line-item header."""
    columns: dict[str, int] = {}
    for i, cell in enumerate(cells):
        name = " ".join(cell.lower().split())
        if re.search(r"description|item|service|particulars|details", name) and "desc" not in columns:
            columns["desc"] = i
        elif re.search(r"qty|quantity|hours|units", name) and "qty" not in columns:
            columns["qty"] = i
        elif re.search(r"price|rate|cost", name) and "%" not in name and "price" not in columns:
            columns["price"] = i
        elif re.search(r"total|amount", name) and "tax" not in name:
            columns["total"] = i
        elif re.search(r"^(?:tax|gst|vat)\b", name) and "%" not in name:
            columns["tax"] = i
    return columns if {"desc", "qty", "price", "total"} <= columns.keys() else None


def _items_from_tables(tables: list[list[list[str]]]) -> list[InvoiceLineItemInput]:
    items: list[InvoiceLineItemInput] = []
    for table in tables:
        columns: dict[str, int] | None = None
        width = 0
        for row in table:
            cells = [(c or "").strip() for c in row]
            header = _header_columns(cells)
            if header:
                columns, width = header, len(cells)
                continue
            item = None
            if columns and len(cells) == width:
                tax = cells[columns["tax"]] if "tax" in columns else None
                item = _item(cells[columns["desc"]], cells[columns["qty"]],
                             cells[columns["price"]], tax, cells[columns["total"]])
            elif len(cells) == 6 and cells[0].isdigit():
                # [#, Description, HSN/SAC, Qty, Unit Price, Line Total]
                item = _item(cells[1], cells[3], cells[4], None, cells[5])
            elif len(cells) == 5:
                # [Description, Qty, Unit Price, Tax, Line Total]
                item = _item(cells[0], cells[1], cells[2], cells[3], cells[4])
            if item:
                items.append(item)
    return items


_OTHER_HEADER = re.compile(r"#|no\.?|s\.?\s*no\.?|code|sku|hsn.*|sac", re.I)


def _items_from_stacked_cells(lines: list[str]) -> list[InvoiceLineItemInput]:
    """Read a table that arrives as one cell per line, header cells first."""
    for start in range(len(lines)):
        for width in range(8, 3, -1):
            header = lines[start : start + width]
            columns = _header_columns(header)
            if (
                columns is None
                or len(header) < width
                or any(
                    i not in columns.values() and not _OTHER_HEADER.fullmatch(cell)
                    for i, cell in enumerate(header)
                )
            ):
                continue
            items = []
            for pos in range(start + width, len(lines) - width + 1, width):
                row = lines[pos : pos + width]
                if any(_SUBTOTAL.match(c) or _TAX.match(c) or _TOTAL.match(c) for c in row):
                    break  # The summary under the table starts here.
                tax = row[columns["tax"]] if "tax" in columns else None
                item = _item(row[columns["desc"]], row[columns["qty"]],
                             row[columns["price"]], tax, row[columns["total"]])
                if item is None:
                    break
                items.append(item)
            if items:
                return items
    return []


_NUM = r"\$?-?[0-9][0-9,]*(?:\.[0-9]+)?"
_ROW_PATTERNS = (
    # Description | Qty | Unit Price | Tax | Line Total
    re.compile(rf"^([^|]+?)\s*\|\s*({_NUM})\s*\|\s*({_NUM})\s*\|\s*({_NUM})\s*\|\s*({_NUM})$"),
    # 1 A4 Copier Paper 4802 20 reams 285.00 5,700.00  (number, description, HSN code, ...)
    re.compile(r"^\d+\s+(.+?)\s+\d{4,8}\s+([0-9.,]+)\s*[a-z]*\s+([0-9,]+\.\d{2})()\s+([0-9,]+\.\d{2})$", re.I),
    # Description   Qty   Unit Price   Tax   Total
    re.compile(rf"^([A-Za-z].{{2,}}?)\s+(\d+(?:\.\d+)?)\s+\$?([0-9,]+\.\d{{2}})\s+\$?([0-9,]+\.\d{{2}})\s+\$?([0-9,]+\.\d{{2}})$"),
    # Description   Qty   Unit Price   Total
    re.compile(rf"^([A-Za-z].{{2,}}?)\s+(\d+(?:\.\d+)?)\s+\$?([0-9,]+\.\d{{2}})()\s+\$?([0-9,]+\.\d{{2}})$"),
)


def _items_from_text(lines: list[str]) -> list[InvoiceLineItemInput]:
    for pattern in _ROW_PATTERNS:
        items = []
        for line in lines:
            match = pattern.match(line)
            if match:
                desc, qty, price, tax, total = match.groups()
                item = _item(desc, qty, price, tax or None, total)
                if item:
                    items.append(item)
        if items:
            return items
    return _items_from_stacked_cells(lines)


# --- Entry point -------------------------------------------------------------

def _parse_one(text: str) -> ExtractedInvoiceData:
    # Side-by-side labels ("Invoice No. 12   Date 3 Dec") become separate lines.
    split = re.sub(
        r"(?:\s{2,}|\s*\|\s*|\s)(?=(?:invoice\s+(?:no|number|date)|due\s+date|dated?|ABN|GSTIN|currency)\b\s*[:.#]?\s*[\dA-Z])",
        "\n", text, flags=re.IGNORECASE,
    )
    lines = [" ".join(line.split()) for line in split.splitlines() if line.strip()]
    raw_lines = _pair_stacked_labels(
        [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    )

    issued, due = _extract_dates(raw_lines)
    if issued is None or due is None:
        issued2, due2 = _extract_dates(lines)
        issued, due = issued or issued2, due or due2
    subtotal, tax, total = _extract_amounts(raw_lines)
    account, routing = _extract_bank(text)
    return ExtractedInvoiceData(
        vendor_name=_extract_vendor_name(raw_lines),
        vendor_tax_id=_extract_tax_id(raw_lines),
        supplier_code=_first(_values_after(raw_lines, r"(?:supplier|vendor)\s+(?:code|id)")),
        invoice_number=_extract_invoice_number(raw_lines) or _extract_invoice_number(lines),
        invoice_date=issued,
        due_date=due,
        currency=_extract_currency(raw_lines),
        subtotal=subtotal,
        tax_amount=tax,
        total_amount=total,
        line_items=_items_from_text(raw_lines),
        bank_account=account,
        bank_routing=routing,
        is_credit_note=bool(re.search(r"\b(?:credit\s+(?:note|memo)|adjustment\s+note)\b", text, re.I)),
    )


def parse_invoice_text(
    text: str,
    layout_hash: str | None = None,
    *,
    tables: list[list[list[str]]] | None = None,
    row_text: str | None = None,
) -> ExtractedInvoiceData:
    """Parse invoice fields.

    `text` follows the PDF's reading order. `row_text` lists the same words cell by cell, row by
    row, and only fills fields the first pass could not read.
    """
    data = _parse_one(text)
    if row_text:
        fallback = _parse_one(row_text)
        for name in ExtractedInvoiceData.model_fields:
            if getattr(data, name) in (None, []):
                setattr(data, name, getattr(fallback, name))
    data.line_items = _items_from_tables(tables or []) or data.line_items
    data.layout_hash = layout_hash
    return data
