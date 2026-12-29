"""Generate the synthetic messy invoices in demo_invoices/messy (python scripts/make_messy_invoices.py)."""

import io
import random
from pathlib import Path

import pymupdf
from PIL import Image, ImageFilter

OUT = Path(__file__).resolve().parents[2] / "demo_invoices" / "messy"
BANK = "Bank: Example Bank   BSB: 062-000   Account No: 1234 5678"


def _brightwater(
    number: str, items: list[tuple], subtotal: str, tax: str, total: str,
    *, bank: str = BANK, title: str = "TAX INVOICE", date: str = "03 Dec 2026", extra: tuple = (),
) -> pymupdf.Document:
    """Draw an ordinary trade invoice: header right, table with rules, totals bottom right."""
    doc = pymupdf.open()
    page = doc.new_page()

    def put(x, y, text, size=10, bold=False):
        page.insert_text((x, y), text, fontsize=size, fontname="hebo" if bold else "helv")

    put(50, 60, "BrightWater Plumbing Pty Ltd", 16, True)
    put(50, 78, "ABN 12 345 678 901")
    put(50, 92, "8 Quay Street, Harbourtown")
    put(400, 60, title, 16, True)
    put(400, 84, f"Invoice No. {number}")
    put(400, 98, f"Date {date}")
    put(50, 135, "Bill To", 10, True)
    put(50, 149, "Harbourtown City Council")
    columns = (55, 330, 390, 480)
    page.draw_rect(pymupdf.Rect(50, 185, 545, 205), fill=(0.88, 0.9, 0.94))
    for x, name in zip(columns, ("Description", "Qty", "Rate", "Amount")):
        put(x, 199, name, 10, True)
    y = 222
    for row in items:
        for x, value in zip(columns, row):
            put(x, y, value)
        y += 20
    y += 15
    for label, value in (*extra, ("Total ex GST", subtotal), ("GST (10%)", tax), ("TOTAL DUE AUD", total)):
        put(370, y, label, 10, label.startswith("TOTAL"))
        put(480, y, value)
        y += 18
    put(50, y + 30, bank, 9)
    put(50, y + 44, "Synthetic test document. Not a request for payment.", 8)
    return doc


ITEMS = [("Replace burst main, Pier Rd", "1", "$950.00", "$950.00"),
         ("Emergency call-out", "2", "$150.00", "$300.00")]


def _photo(doc: pymupdf.Document, angle: float, blur: float, noise: int, width: int) -> bytes:
    """Turn a page into a crooked, blurred, noisy phone photo."""
    random.seed(7)
    image = Image.open(io.BytesIO(doc[0].get_pixmap(dpi=200).tobytes("png"))).convert("L")
    image = image.rotate(angle, expand=True, fillcolor=205).filter(ImageFilter.GaussianBlur(blur))
    image = image.resize((width, int(image.height * width / image.width)))
    pixels = image.load()
    for x in range(image.width):
        for y in range(image.height):
            shade = int(35 * x / image.width)
            pixels[x, y] = max(0, min(255, pixels[x, y] - shade + random.randint(-noise, noise)))
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, "JPEG", quality=55)
    return buffer.getvalue()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    def save(name: str, doc: pymupdf.Document) -> None:
        doc.save(OUT / name, deflate=True, garbage=3)

    original = _brightwater("BW/2291", ITEMS, "$1,250.00", "$125.00", "$1,375.00")
    save("m1_trade_layout.pdf", original)
    (OUT / "m2_phone_photo_of_m1.jpg").write_bytes(_photo(original, 2.5, 1.1, 14, 1300))
    save("m3_revised_total.pdf", _brightwater(
        "BW/2291", [ITEMS[0], ("Emergency call-out", "3", "$150.00", "$450.00")],
        "$1,400.00", "$140.00", "$1,540.00", date="10 Dec 2026"))
    save("m4_changed_bank.pdf", _brightwater(
        "BW/2304", [("Hydrant inspection", "4", "$80.00", "$320.00")], "$320.00", "$32.00", "$352.00",
        bank="NEW BANK DETAILS   BSB: 999-111   Account No: 8888 7777", date="12 Dec 2026"))
    save("m5_credit_note.pdf", _brightwater(
        "CN-118", [("Refund: call-out", "-1", "$150.00", "-$150.00")], "-$150.00", "-$15.00",
        "-$165.00", title="CREDIT NOTE", date="15 Dec 2026"))
    save("m6_freight_outside_table.pdf", _brightwater(
        "BW/2310", [("Copper pipe 22mm", "20", "$12.50", "$250.00")], "$285.00", "$28.50", "$313.50",
        date="16 Dec 2026", extra=(("Freight", "$35.00"),)))

    pages = _brightwater(
        "BW/2315", [(f"Site visit {i}", "1", "$100.00", "$100.00") for i in range(1, 11)],
        "$1,500.00", "$150.00", "$1,650.00", date="18 Dec 2026")
    first = pages[0]
    first.draw_rect(pymupdf.Rect(360, 425, 560, 520), color=(1, 1, 1), fill=(1, 1, 1))
    first.add_redact_annot(pymupdf.Rect(360, 425, 560, 520))
    first.apply_redactions()
    first.insert_text((370, 440), "Carried forward   $1,000.00", fontsize=10)
    second = _brightwater(
        "BW/2315", [(f"Site visit {i}", "1", "$100.00", "$100.00") for i in range(11, 16)],
        "$1,500.00", "$150.00", "$1,650.00", date="18 Dec 2026")
    pages.insert_pdf(second)
    save("m7_two_pages.pdf", pages)

    german = pymupdf.open()
    page = german.new_page()
    for i, line in enumerate((
        "Hafenbau GmbH", "USt-IdNr. DE123456789", "Rechnung Nr. 2026-0815", "Rechnungsdatum: 05.12.2026",
        "", "Kranwartung    1    1.200,00    1.200,00", "", "Nettobetrag    1.200,00 EUR",
        "MwSt. 19%    228,00 EUR", "Gesamtbetrag    1.428,00 EUR",
    )):
        page.insert_text((50, 70 + 20 * i), line, fontsize=11)
    save("m8_german.pdf", german)

    (OUT / "m9_very_poor_photo.jpg").write_bytes(_photo(
        _brightwater("BW/2320", [("Valve service", "2", "$75.00", "$150.00")], "$150.00", "$15.00",
                     "$165.00", date="19 Dec 2026"), 6, 2.6, 30, 620))


if __name__ == "__main__":
    main()
