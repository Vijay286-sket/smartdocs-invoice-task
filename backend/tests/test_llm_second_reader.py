"""Tests for the optional LLM second-reader integration."""

from datetime import date
from decimal import Decimal
from unittest.mock import patch

import httpx

from app.core.config import Settings
from app.schemas.invoice import ExtractedInvoiceData
from app.services.llm_service import apply_llm_second_reader, redact_bank_lines


def _gemini_settings() -> Settings:
    return Settings(
        DATABASE_URL=None,
        LLM_BASE_URL="https://generativelanguage.googleapis.com/v1beta/openai",
        LLM_API_KEY="test-key-not-real",
        LLM_MODEL="gemini-2.5-flash",
    )


def test_llm_second_reader_disabled_by_default() -> None:
    """When LLM settings are unset, apply_llm_second_reader returns ai_status=off."""
    data = ExtractedInvoiceData(vendor_name="Acme Ltd")
    result = apply_llm_second_reader(
        data,
        "Vendor: Acme Ltd",
        Settings(DATABASE_URL=None, LLM_BASE_URL=None, LLM_API_KEY=None, LLM_MODEL=None),
    )
    assert result == {"ai_status": "off"}


def test_redact_bank_lines_removes_sensitive_lines() -> None:
    """Bank detail lines are stripped before text is sent to the LLM."""
    text = "\n".join(
        [
            "Vendor Name: Civic Roadworks",
            "Invoice Number: INV-100",
            "BSB: 062-000",
            "Account No",
            "12345678",
            "Total Amount: 550.00",
        ]
    )
    redacted = redact_bank_lines(text)
    assert "062-000" not in redacted
    assert "12345678" not in redacted
    assert "Civic Roadworks" in redacted
    assert "INV-100" in redacted


def test_llm_fills_empty_fields_and_records_disagreements_without_overwriting() -> None:
    """AI fills only missing grounded fields, never overwrites existing parser values."""
    text = "\n".join(
        [
            "Metro Waste Services",
            "Invoice Number: INV-200",
            "Invoice Date: 2026-12-10",
            "Currency: AUD",
            "Total Amount: 220.00",
        ]
    )
    data = ExtractedInvoiceData(
        vendor_name="Metro Waste Services",
        invoice_number="INV-200",
        invoice_date=date(2026, 12, 10),
        currency=None,  # Missing from rules parser
        total_amount=Decimal("220.00"),
    )

    mock_raw = {
        "vendor_name": "Metro Waste Services",
        "invoice_number": "INV-200",
        "invoice_date": "2026-12-10",
        "currency": "AUD",  # Grounded in text -> should fill
        "total_amount": "999.99",  # Not in text -> rejected by _grounded
        "due_date": "2027-01-01",  # Not in text -> rejected by _grounded
    }

    with patch("app.services.llm_service._call_model", return_value=mock_raw):
        result = apply_llm_second_reader(data, text, _gemini_settings())

    assert result["ai_status"] == "used"
    assert result["ai_provider"] == "Google Gemini"
    assert result["ai_model"] == "gemini-2.5-flash"
    assert result["ai_filled"] == ["currency"]
    assert data.currency == "AUD"
    assert data.total_amount == Decimal("220.00")
    assert result["ai_disputed"] == {}


def test_llm_disagreement_is_recorded_without_overwriting() -> None:
    """When grounded AI output disagrees with rules parser, rules value is kept."""
    text = "\n".join(
        [
            "Metro Waste Services",
            "Invoice Number: INV-200",
            "Alt Ref: INV-201",
            "Invoice Date: 2026-12-10",
            "Total Amount: 220.00",
        ]
    )
    data = ExtractedInvoiceData(
        vendor_name="Metro Waste Services",
        invoice_number="INV-200",
        invoice_date=date(2026, 12, 10),
        total_amount=Decimal("220.00"),
    )

    mock_raw = {
        "invoice_number": "INV-201",  # Grounded in text, disagrees with INV-200
        "invoice_date": "2026-12-10",
        "total_amount": "220.00",
    }

    with patch("app.services.llm_service._call_model", return_value=mock_raw):
        result = apply_llm_second_reader(data, text, _gemini_settings())

    assert data.invoice_number == "INV-200"
    assert result["ai_disputed"] == {"invoice_number": "INV-201"}


def test_llm_graceful_fallback_on_http_error() -> None:
    """Network or API failures fall back gracefully with ai_status=failed."""
    data = ExtractedInvoiceData(vendor_name="Metro Waste Services")

    with patch(
        "app.services.llm_service._call_model",
        side_effect=httpx.ConnectError("network down"),
    ):
        result = apply_llm_second_reader(data, "Metro Waste Services", _gemini_settings())

    assert result["ai_status"] == "failed"
    assert result["ai_provider"] == "Google Gemini"
    assert result["ai_model"] == "gemini-2.5-flash"
