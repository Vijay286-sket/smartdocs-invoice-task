"""Thin API routes for invoice upload, inspection, correction, and review."""

import uuid

from fastapi import APIRouter, Depends, File, Response, UploadFile
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.invoice import (
    InvoiceDetailRead,
    InvoiceIntakeRead,
    InvoiceRead,
    InvoiceReviewCreate,
    InvoiceReviewRead,
    InvoiceUpdateRequest,
    UploadInvoiceResponse,
)
from app.services.invoice_service import (
    get_invoice_detail,
    get_invoice_document,
    list_intakes,
    list_invoices,
    process_invoice_upload,
    submit_invoice_review,
    update_invoice_fields,
)

router = APIRouter(prefix="/invoices", tags=["invoices"])


@router.post(
    "/upload",
    response_model=UploadInvoiceResponse,
    summary="Upload and verify an invoice PDF",
)
def upload_invoice(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> UploadInvoiceResponse:
    """Validate, hash, read, check and store an invoice. Runs in a worker thread because OCR is slow."""
    content = file.file.read(settings.MAX_UPLOAD_BYTES + 1)
    return process_invoice_upload(
        db,
        content=content,
        filename=file.filename or "upload.pdf",
        settings=settings,
    )


@router.get(
    "/intakes",
    response_model=list[InvoiceIntakeRead],
    summary="List upload intake attempts",
)
def get_intakes(db: Session = Depends(get_db)) -> list[InvoiceIntakeRead]:
    """Return all recorded upload intake attempts, including duplicates and failures."""
    return list_intakes(db)


@router.get(
    "",
    response_model=list[InvoiceRead],
    summary="List extracted invoices",
)
def get_invoices(db: Session = Depends(get_db)) -> list[InvoiceRead]:
    """Return extracted invoices ordered by newest first."""
    return list_invoices(db)


@router.get(
    "/{invoice_id}",
    response_model=InvoiceDetailRead,
    summary="Get invoice details",
)
def get_invoice(
    invoice_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> InvoiceDetailRead:
    """Return full invoice details, line items, reviews, and verification reasons."""
    return get_invoice_detail(db, invoice_id)


@router.get("/{invoice_id}/document", summary="View the original uploaded file")
def get_document(invoice_id: uuid.UUID, db: Session = Depends(get_db)) -> Response:
    """Return the original file for display beside the extracted fields."""
    document = get_invoice_document(db, invoice_id)
    return Response(
        content=document.content,
        media_type=document.media_type,
        headers={"Content-Disposition": "inline", "X-Content-Type-Options": "nosniff"},
    )


@router.patch(
    "/{invoice_id}",
    response_model=InvoiceDetailRead,
    summary="Correct extracted invoice fields",
)
def patch_invoice(
    invoice_id: uuid.UUID,
    payload: InvoiceUpdateRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> InvoiceDetailRead:
    """Apply manual corrections and re-run deterministic verification."""
    return update_invoice_fields(db, invoice_id, payload, settings)


@router.post(
    "/{invoice_id}/reviews",
    response_model=InvoiceReviewRead,
    summary="Submit human review decision",
)
def review_invoice(
    invoice_id: uuid.UUID,
    payload: InvoiceReviewCreate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> InvoiceReviewRead:
    """Record a human review decision and update invoice lifecycle status."""
    return submit_invoice_review(db, invoice_id, payload, settings)
