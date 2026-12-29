"""Tests for the rules that stop a wrong or repeated payment."""

import json

import httpx
import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.seed import seed_demo_suppliers
from app.services import llm_service
from app.services.invoice_parser import parse_invoice_text

URL = "/api/v1/invoices"
BASE = """Vendor: BrightWater Plumbing Pty Ltd
ABN: 12 345 678 901
Invoice Number: {number}
Invoice Date: 2026-12-01
Currency: AUD
Pipe repair | 10 | 100.00 | 0.00 | {sub}
Subtotal: {sub}
Tax: 100.00
Total: {total}
{extra}"""


def _pdf(text: str) -> bytes:
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 60), text, fontsize=10)
    return doc.tobytes()


def _invoice(number="T-1", sub="1000.00", total="1100.00", extra="") -> str:
    return BASE.format(number=number, sub=sub, total=total, extra=extra)


@pytest.fixture
def api(client: TestClient, db_session: Session) -> TestClient:
    seed_demo_suppliers(db_session)
    return client


def _upload(api: TestClient, text: str, name: str = "a.pdf") -> dict:
    response = api.post(f"{URL}/upload", files={"file": (name, _pdf(text), "application/pdf")})
    assert response.status_code == 200, response.text
    return response.json()["invoice"]


def _get(api: TestClient, invoice: dict) -> dict:
    return api.get(f"{URL}/{invoice['id']}").json()


def _codes(invoice: dict) -> set[str]:
    return {r["code"] for r in invoice["verification_reasons"]}


def _review(api: TestClient, invoice: dict, decision="approved", comments=None, who="sup@x.test"):
    return api.post(
        f"{URL}/{invoice['id']}/reviews",
        json={"reviewer_email": who, "decision": decision, "comments": comments},
    )


def _patch(api: TestClient, invoice: dict, **fields):
    body = {"actor_email": "clerk@x.test", "reason": "test", **fields}
    return api.patch(f"{URL}/{invoice['id']}", json=body)


def test_same_bill_as_a_different_file_cannot_be_approved_twice(api: TestClient) -> None:
    first = _upload(api, _invoice())
    assert first["verification_status"] == "passed"
    copy = _upload(api, _invoice(extra="Scanned copy"))

    # Both copies are flagged, not only the later one.
    assert "REV_POTENTIAL_DUPLICATE" in _codes(copy)
    assert "REV_POTENTIAL_DUPLICATE" in _codes(_get(api, first))
    assert copy["duplicate_matches"][0]["candidate"]["id"] == first["id"]

    assert _review(api, first).status_code == 400  # Warnings need an explanation.
    assert _review(api, first, comments="Kept the original").status_code == 200
    blocked = _review(api, copy, comments="Looks fine")
    assert blocked.status_code == 409
    assert "twice" in blocked.json()["detail"]
    assert "ERR_DUP_PAID" in _codes(_get(api, copy))


def test_rejecting_the_copy_clears_the_original(api: TestClient) -> None:
    first = _upload(api, _invoice())
    copy = _upload(api, _invoice(extra="Scanned copy"))
    assert _review(api, copy, "rejected").status_code == 200
    assert _get(api, first)["verification_status"] == "passed"


def test_revised_invoice_supersedes_the_earlier_version(api: TestClient) -> None:
    first = _upload(api, _invoice())
    assert _review(api, first).status_code == 200
    revised = _upload(api, _invoice(sub="1000.00", total="1100.00").replace("100.00", "200.00", 1)
                      .replace("1000.00", "2000.00").replace("1100.00", "2100.00"))
    assert "REV_REVISED_INV" in _codes(revised)
    assert revised["revision_seq"] == 2
    assert revised["invoice_group_id"] == first["invoice_group_id"]
    assert _review(api, revised, comments="Supplier confirmed the new total").status_code == 200
    assert _get(api, first)["lifecycle_status"] == "superseded"


def test_different_invoices_from_one_supplier_are_not_duplicates(api: TestClient) -> None:
    _upload(api, _invoice("T-1"))
    other = _upload(api, _invoice("T-2").replace("Pipe repair", "Drain survey"))
    assert other["verification_status"] == "passed"


def test_invalid_invoice_cannot_be_approved(api: TestClient) -> None:
    invoice = _upload(api, _invoice(total="9999.00"))
    assert invoice["verification_status"] == "invalid"
    assert _review(api, invoice, comments="Please pay").status_code == 409
    assert _get(api, invoice)["lifecycle_status"] == "in_review"


def test_approved_invoice_is_locked_until_returned(api: TestClient) -> None:
    invoice = _upload(api, _invoice())
    assert _review(api, invoice).status_code == 200
    assert _patch(api, invoice, total_amount="90000").status_code == 409
    assert _get(api, invoice)["total_amount"] == "1100.0000"
    assert _review(api, invoice, "returned_for_correction").status_code == 200
    assert _patch(api, invoice, due_date="2026-12-31").status_code == 200


def test_anyone_who_corrected_cannot_approve(api: TestClient) -> None:
    invoice = _upload(api, _invoice())
    _patch(api, invoice, due_date="2026-12-30", actor_email="first@x.test")
    _patch(api, invoice, due_date="2026-12-31", actor_email="second@x.test")
    assert _review(api, invoice, who="First@x.test").status_code == 400
    assert _review(api, invoice, who="third@x.test").status_code == 200


def test_missing_values_stay_empty_and_findings_survive_reopening(api: TestClient) -> None:
    text = "Vendor: BrightWater Plumbing Pty Ltd\nInvoice Number: T-9\nCurrency: AUD\nTotal: 500.00\n"
    uploaded = _upload(api, text)
    assert uploaded["invoice_date"] is None
    assert uploaded["subtotal"] is None and uploaded["tax_amount"] is None
    reopened = _get(api, uploaded)
    assert reopened["verification_reasons"] == uploaded["verification_reasons"]
    assert reopened["verification_status"] == "invalid"
    # A correction elsewhere must not make the missing date look present.
    assert _patch(api, uploaded, due_date="2027-01-01").json()["verification_status"] == "invalid"


def test_tax_id_mismatch_survives_reopening(api: TestClient) -> None:
    uploaded = _upload(api, _invoice().replace("12 345 678 901", "99 999 999 999"))
    assert "REV_SUPPLIER_MISMATCH" in _codes(uploaded)
    assert "REV_SUPPLIER_MISMATCH" in _codes(_get(api, uploaded))


def test_bank_details_are_compared_with_the_approved_record(api: TestClient) -> None:
    good = _upload(api, _invoice("B-1", extra="BSB: 062-000\nAccount No: 1234 5678"))
    assert good["verification_status"] == "passed"
    changed = _upload(api, _invoice("B-2", extra="BSB: 062-000\nAccount No: 9999 0000")
                      .replace("Pipe repair", "Other work"))
    assert "REV_BANK_CHANGE" in _codes(changed)
    assert "99990000" not in json.dumps(changed)


def test_line_items_and_supplier_can_be_corrected(api: TestClient) -> None:
    invoice = _upload(api, _invoice().replace("BrightWater Plumbing Pty Ltd", "Br1ghtWater").replace(
        "ABN: 12 345 678 901\n", ""))
    assert "REV_NEW_SUPPLIER" in _codes(invoice)
    line = {"description": "Pipe repair", "quantity": "10", "unit_price": "100",
            "tax_amount": "0", "line_total": "1000"}
    fixed = _patch(api, invoice, vendor_name="BrightWater Plumbing Pty Ltd",
                   vendor_tax_id="12345678901", line_items=[line, ]).json()
    assert fixed["verification_status"] == "passed"
    assert len(fixed["line_items"]) == 1


def test_original_file_is_served_and_images_are_accepted(api: TestClient) -> None:
    invoice = _upload(api, _invoice())
    served = api.get(f"{URL}/{invoice['id']}/document")
    assert served.headers["content-type"] == "application/pdf"
    assert served.content.startswith(b"%PDF-")
    fake = api.post(f"{URL}/upload", files={"file": ("a.pdf", b"MZ not a pdf", "application/pdf")})
    assert fake.status_code == 400


def test_failed_upload_can_be_retried(api: TestClient) -> None:
    blank = pymupdf.open()
    blank.new_page()
    data = blank.tobytes()
    for _ in range(2):
        body = api.post(f"{URL}/upload", files={"file": ("b.pdf", data, "application/pdf")}).json()
        assert body["intake"]["intake_status"] == "processing_failed"
        assert body["is_duplicate"] is False


# --- Optional LLM second reader (the HTTP call is faked) ---------------------

_LLM = Settings(LLM_BASE_URL="http://llm.test/v1", LLM_API_KEY="k", LLM_MODEL="m")
_TEXT = """TAX INVOICE
Issued by Harbour Cleaning Services
Invoice No. HC-77
3 December 2026
Total 220.00
Account No: 1234 5678"""


def _fake_model(monkeypatch, answer: dict, sent: list | None = None) -> None:
    def post(url, **kwargs):
        if sent is not None:
            sent.append(kwargs["json"]["messages"][1]["content"])
        body = {"choices": [{"message": {"content": json.dumps(answer)}}]}
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(llm_service.httpx, "post", post)


def test_llm_fills_only_values_that_are_in_the_document(monkeypatch) -> None:
    sent: list[str] = []
    _fake_model(monkeypatch, {
        "vendor_name": "Harbour Cleaning Services", "invoice_date": "2026-12-03",
        "tax_amount": 20, "total_amount": "999.00", "currency": "AUD",
    }, sent)
    data = parse_invoice_text(_TEXT)
    meta = llm_service.apply_llm_second_reader(data, _TEXT, _LLM)
    assert data.vendor_name == "Harbour Cleaning Services"
    assert set(meta["ai_filled"]) == {"vendor_name", "invoice_date"}
    assert data.tax_amount is None and data.currency is None  # Not printed, so refused.
    assert str(data.total_amount) == "220.00" and meta["ai_disputed"] == {}
    assert "1234 5678" not in sent[0]  # Bank details never leave the system.


def test_llm_disagreement_is_reported_not_applied(monkeypatch) -> None:
    text = _TEXT + "\nDeposit 50.00"
    _fake_model(monkeypatch, {"total_amount": "50.00"})
    data = parse_invoice_text(text)
    meta = llm_service.apply_llm_second_reader(data, text, _LLM)
    assert str(data.total_amount) == "220.00"
    assert meta["ai_disputed"] == {"total_amount": "50.00"}


def test_llm_failure_does_not_stop_processing(monkeypatch) -> None:
    def post(*_args, **_kwargs):
        raise httpx.ConnectTimeout("slow")

    monkeypatch.setattr(llm_service.httpx, "post", post)
    data = parse_invoice_text(_TEXT)
    assert llm_service.apply_llm_second_reader(data, _TEXT, _LLM) == {"ai_status": "failed"}


# --- Layouts the parser used to get wrong -------------------------------------


def test_everyday_layout() -> None:
    data = parse_invoice_text(
        "TAX INVOICE\nBrightWater Plumbing Pty Ltd\nABN 12 345 678 901\n"
        "Invoice No. BW/2291   Date 03 Dec 2026\n"
        "Total ex GST $1,250.00\nGST (10%) $125.00\nTOTAL DUE $1,375.00\n"
    )
    assert data.vendor_name == "BrightWater Plumbing Pty Ltd"
    assert (data.invoice_number, str(data.invoice_date)) == ("BW/2291", "2026-12-03")
    assert [str(v) for v in (data.subtotal, data.tax_amount, data.total_amount)] == [
        "1250.00", "125.00", "1375.00"]
    assert data.currency is None  # "$" alone could be several currencies.


def test_credit_note_keeps_its_sign() -> None:
    data = parse_invoice_text("CREDIT NOTE\nTotal: -$110.00")
    assert data.is_credit_note and str(data.total_amount) == "-110.00"
