"""Invoice upload, persistence, correction, and human review services."""

import hashlib
import uuid
from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings
from app.models.audit_log import AuditLog
from app.models.enums import (
    IntakeStatus,
    InvoiceLifecycleStatus,
    InvoiceVerificationStatus,
    ReviewDecision,
    UserRole,
)
from app.models.intake import InvoiceIntake
from app.models.invoice import Invoice, InvoiceLineItem
from app.models.invoice_review import InvoiceReview
from app.models.supplier import Supplier
from app.models.user import User
from app.schemas.invoice import (
    ExtractedInvoiceData,
    InvoiceDetailRead,
    InvoiceIntakeRead,
    InvoiceLineItemInput,
    InvoiceRead,
    InvoiceReviewCreate,
    InvoiceReviewRead,
    InvoiceUpdateRequest,
    UploadInvoiceResponse,
    VerificationReason,
    VerificationResult,
)
from app.services.invoice_parser import parse_invoice_text
from app.services.pdf_extractor import (
    PDFValidationError,
    extract_pdf_text,
    save_upload_file,
    validate_and_hash_pdf,
)
from app.services.verification import (
    compute_line_items_signature,
    normalize_invoice_number,
    verify_invoice_data,
)


def _resolve_supplier(db: Session, extracted: ExtractedInvoiceData) -> Supplier | None:
    """Resolve an existing supplier by code, tax ID, or legal name (never bank details)."""
    if extracted.supplier_code:
        supplier = db.scalar(
            select(Supplier).where(Supplier.supplier_code == extracted.supplier_code)
        )
        if supplier:
            return supplier
    if extracted.vendor_tax_id:
        supplier = db.scalar(
            select(Supplier).where(
                Supplier.tax_registration_number == extracted.vendor_tax_id
            )
        )
        if supplier:
            return supplier
    if extracted.vendor_name:
        supplier = db.scalar(
            select(Supplier).where(
                func.lower(Supplier.legal_name) == extracted.vendor_name.strip().lower()
            )
        )
        if supplier:
            return supplier
    return None


def _compute_supplier_cluster_key(
    supplier: Supplier | None,
    extracted: ExtractedInvoiceData,
) -> str | None:
    """Compute supplier cluster key from supplier ID or normalized tax/name (never bank info)."""
    if supplier is not None:
        return f"sup:{supplier.id}"
    if extracted.vendor_tax_id:
        return f"tax:{extracted.vendor_tax_id.strip().upper()}"
    if extracted.vendor_name:
        slug = "".join(ch for ch in extracted.vendor_name.lower() if ch.isalnum())
        return f"name:{hashlib.sha256(slug.encode('utf-8')).hexdigest()[:16]}"
    return None


def _get_or_create_user(
    db: Session,
    email: str,
    full_name: str,
    role: UserRole = UserRole.SUPERVISOR,
) -> User:
    """Find or create a reviewer/actor user for MVP workflow tracking."""
    user = db.scalar(select(User).where(User.email == email))
    if user:
        return user
    user = User(
        email=email,
        password_hash="mvp-placeholder-hash",
        full_name=full_name,
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def _append_audit_log(
    db: Session,
    *,
    entity_type: str,
    entity_id: uuid.UUID,
    action: str,
    actor_user_id: uuid.UUID | None = None,
    before_data: dict | None = None,
    after_data: dict | None = None,
    reason: str | None = None,
) -> None:
    """Append an immutable audit log record."""
    db.add(
        AuditLog(
            actor_user_id=actor_user_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            before_data=before_data,
            after_data=after_data,
            reason=reason,
        )
    )


def _build_invoice_detail(
    invoice: Invoice,
    reasons: list[VerificationReason] | None = None,
) -> InvoiceDetailRead:
    """Convert an Invoice ORM instance to InvoiceDetailRead."""
    if reasons is None:
        extracted = ExtractedInvoiceData(
            vendor_name=invoice.supplier.legal_name if invoice.supplier else None,
            invoice_number=invoice.invoice_number,
            invoice_date=invoice.invoice_date,
            due_date=invoice.due_date,
            currency=invoice.currency,
            subtotal=invoice.subtotal,
            tax_amount=invoice.tax_amount,
            total_amount=invoice.total_amount,
            line_items=[
                InvoiceLineItemInput(
                    description=li.description,
                    quantity=li.quantity,
                    unit_price=li.unit_price,
                    tax_amount=li.tax_amount,
                    line_total=li.line_total,
                )
                for li in invoice.line_items
            ],
        )
        reasons = verify_invoice_data(extracted, supplier=invoice.supplier).reasons

    return InvoiceDetailRead(
        id=invoice.id,
        supplier_id=invoice.supplier_id,
        supplier_name=invoice.supplier.legal_name if invoice.supplier else None,
        invoice_number=invoice.invoice_number,
        normalized_invoice_number=invoice.normalized_invoice_number,
        invoice_date=invoice.invoice_date,
        due_date=invoice.due_date,
        currency=invoice.currency,
        subtotal=invoice.subtotal,
        tax_amount=invoice.tax_amount,
        total_amount=invoice.total_amount,
        document_sha256=invoice.document_sha256,
        lifecycle_status=invoice.lifecycle_status,
        verification_status=invoice.verification_status,
        invoice_group_id=invoice.invoice_group_id,
        revision_seq=invoice.revision_seq,
        created_at=invoice.created_at,
        updated_at=invoice.updated_at,
        line_items=invoice.line_items,
        reviews=invoice.reviews,
        duplicate_matches=invoice.duplicate_matches,
        verification_reasons=reasons,
    )


def _load_invoice_with_relations(db: Session, invoice_id: uuid.UUID) -> Invoice | None:
    """Load an invoice with supplier, line items, reviews, and duplicate matches."""
    stmt = (
        select(Invoice)
        .options(
            selectinload(Invoice.supplier),
            selectinload(Invoice.line_items),
            selectinload(Invoice.reviews),
            selectinload(Invoice.duplicate_matches),
        )
        .where(Invoice.id == invoice_id)
    )
    return db.scalar(stmt)


def process_invoice_upload(
    db: Session,
    *,
    content: bytes,
    filename: str,
    settings: Settings,
) -> UploadInvoiceResponse:
    """Validate, hash, extract, verify, and persist an uploaded invoice PDF."""
    try:
        sha256 = validate_and_hash_pdf(content, filename, settings.MAX_UPLOAD_BYTES)
    except PDFValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    save_upload_file(content, sha256, settings.UPLOAD_DIR)

    # 1. Exact-file duplicate check against prior intakes (preserve every upload attempt)
    prior_intake = db.scalar(
        select(InvoiceIntake)
        .where(InvoiceIntake.document_sha256 == sha256)
        .order_by(InvoiceIntake.received_at.asc())
    )

    if prior_intake is not None:
        dup_intake = InvoiceIntake(
            document_sha256=sha256,
            original_filename=filename,
            invoice_id=prior_intake.invoice_id,
            duplicate_of_intake_id=prior_intake.id,
            intake_status=IntakeStatus.DUPLICATE_QUARANTINED,
        )
        db.add(dup_intake)
        db.flush()

        _append_audit_log(
            db,
            entity_type="invoice_intake",
            entity_id=dup_intake.id,
            action="DUPLICATE_INTAKE_DETECTED",
            after_data={
                "document_sha256": sha256,
                "duplicate_of_intake_id": str(prior_intake.id),
                "linked_invoice_id": str(prior_intake.invoice_id)
                if prior_intake.invoice_id
                else None,
            },
        )
        db.commit()
        db.refresh(dup_intake)

        prior_invoice_detail: InvoiceDetailRead | None = None
        if prior_intake.invoice_id:
            prior_inv = _load_invoice_with_relations(db, prior_intake.invoice_id)
            if prior_inv:
                dup_reason = VerificationReason(
                    code="ERR_DUP_SUBMISSION",
                    severity="error",
                    message=(
                        f"Exact SHA-256 duplicate of intake {prior_intake.id} "
                        f"({prior_intake.original_filename})."
                    ),
                )
                prior_invoice_detail = _build_invoice_detail(prior_inv, [dup_reason])

        verification = VerificationResult(
            verification_status=InvoiceVerificationStatus.INVALID,
            reasons=[
                VerificationReason(
                    code="ERR_DUP_SUBMISSION",
                    severity="error",
                    message=(
                        f"Exact SHA-256 duplicate of prior upload '{prior_intake.original_filename}'."
                    ),
                )
            ],
        )
        return UploadInvoiceResponse(
            intake=InvoiceIntakeRead.model_validate(dup_intake),
            invoice=prior_invoice_detail,
            verification=verification,
            is_duplicate=True,
            message="Exact duplicate PDF detected; intake quarantined and linked to original upload.",
        )

    # 2. Extract text with hybrid PyMuPDF + OpenOCRv2 fallback
    extraction = extract_pdf_text(
        content,
        ocr_enabled=settings.OCR_ENABLED,
        min_native_chars=settings.MIN_NATIVE_TEXT_CHARS,
        ocr_max_pages=settings.OCR_MAX_PAGES,
        ocr_dpi=settings.OCR_DPI,
        ocr_timeout_seconds=settings.OCR_TIMEOUT_SECONDS,
    )
    if not extraction.success:
        failed_intake = InvoiceIntake(
            document_sha256=sha256,
            original_filename=filename,
            invoice_id=None,
            intake_status=IntakeStatus.PROCESSING_FAILED,
        )
        db.add(failed_intake)
        db.flush()

        _append_audit_log(
            db,
            entity_type="invoice_intake",
            entity_id=failed_intake.id,
            action="EXTRACTION_FAILED",
            after_data={
                "error_code": extraction.error_code,
                "error_message": extraction.error_message,
                "extraction_method": extraction.extraction_method,
                "pages_total": extraction.page_count,
                "pages_native_text": extraction.pages_native_text,
                "pages_ocr": extraction.pages_ocr,
                "ocr_failures": extraction.ocr_failures,
                "extraction_warnings": extraction.extraction_warnings,
            },
        )
        db.commit()
        db.refresh(failed_intake)

        verification = VerificationResult(
            verification_status=InvoiceVerificationStatus.INVALID,
            reasons=[
                VerificationReason(
                    code=extraction.error_code or "EXTRACTION_FAILED",
                    severity="error",
                    message=extraction.error_message or "PDF text extraction failed.",
                )
            ],
        )
        return UploadInvoiceResponse(
            intake=InvoiceIntakeRead.model_validate(failed_intake),
            invoice=None,
            verification=verification,
            is_duplicate=False,
            message=extraction.error_message or "PDF extraction failed.",
        )

    # 3. Deterministic structured parsing & verification
    extracted = parse_invoice_text(extraction.text, layout_hash=extraction.layout_hash)
    supplier = _resolve_supplier(db, extracted)
    verification = verify_invoice_data(extracted, supplier=supplier, is_exact_duplicate=False)

    inv_number = extracted.invoice_number or "MISSING"
    norm_number = normalize_invoice_number(extracted.invoice_number) or "MISSING"
    inv_date = extracted.invoice_date or date.today()
    currency = extracted.currency or "UNK"
    total_amt = extracted.total_amount if extracted.total_amount is not None else Decimal("0.00")
    tax_amt = extracted.tax_amount if extracted.tax_amount is not None else Decimal("0.00")
    subtotal_amt = (
        extracted.subtotal
        if extracted.subtotal is not None
        else (total_amt - tax_amt if extracted.total_amount is not None else Decimal("0.00"))
    )

    invoice = Invoice(
        supplier_id=supplier.id if supplier else None,
        invoice_number=inv_number,
        normalized_invoice_number=norm_number,
        invoice_date=inv_date,
        due_date=extracted.due_date,
        currency=currency,
        subtotal=subtotal_amt,
        tax_amount=tax_amt,
        total_amount=total_amt,
        document_sha256=sha256,
        supplier_cluster_key=_compute_supplier_cluster_key(supplier, extracted),
        layout_hash=extracted.layout_hash,
        line_items_signature=compute_line_items_signature(extracted.line_items),
        lifecycle_status=InvoiceLifecycleStatus.IN_REVIEW,
        verification_status=verification.verification_status,
        invoice_group_id=uuid.uuid4(),
        revision_seq=1,
    )
    db.add(invoice)
    db.flush()

    for item in extracted.line_items:
        db.add(
            InvoiceLineItem(
                invoice_id=invoice.id,
                description=item.description,
                quantity=item.quantity,
                unit_price=item.unit_price,
                tax_amount=item.tax_amount,
                line_total=item.line_total,
            )
        )

    intake = InvoiceIntake(
        document_sha256=sha256,
        original_filename=filename,
        invoice_id=invoice.id,
        intake_status=IntakeStatus.COMPLETED,
    )
    db.add(intake)
    db.flush()

    _append_audit_log(
        db,
        entity_type="invoice",
        entity_id=invoice.id,
        action="INVOICE_EXTRACTED_AND_VERIFIED",
        after_data={
            "verification_status": verification.verification_status.value,
            "reason_codes": [r.code for r in verification.reasons],
            "extraction_method": extraction.extraction_method,
            "pages_total": extraction.page_count,
            "pages_native_text": extraction.pages_native_text,
            "pages_ocr": extraction.pages_ocr,
            "ocr_failures": extraction.ocr_failures,
            "ocr_confidence": extraction.ocr_confidence,
            "extraction_warnings": extraction.extraction_warnings,
        },
    )
    db.commit()
    db.refresh(intake)

    loaded = _load_invoice_with_relations(db, invoice.id)
    detail = _build_invoice_detail(loaded, verification.reasons) if loaded else None

    return UploadInvoiceResponse(
        intake=InvoiceIntakeRead.model_validate(intake),
        invoice=detail,
        verification=verification,
        is_duplicate=False,
        message="Invoice uploaded, extracted, and verified.",
    )


def list_invoices(db: Session) -> list[InvoiceRead]:
    """Return all invoices ordered by newest first."""
    stmt = (
        select(Invoice)
        .options(selectinload(Invoice.supplier))
        .order_by(desc(Invoice.created_at))
    )
    rows = db.scalars(stmt).all()
    return [
        InvoiceRead(
            id=inv.id,
            supplier_id=inv.supplier_id,
            supplier_name=inv.supplier.legal_name if inv.supplier else None,
            invoice_number=inv.invoice_number,
            normalized_invoice_number=inv.normalized_invoice_number,
            invoice_date=inv.invoice_date,
            due_date=inv.due_date,
            currency=inv.currency,
            subtotal=inv.subtotal,
            tax_amount=inv.tax_amount,
            total_amount=inv.total_amount,
            document_sha256=inv.document_sha256,
            lifecycle_status=inv.lifecycle_status,
            verification_status=inv.verification_status,
            invoice_group_id=inv.invoice_group_id,
            revision_seq=inv.revision_seq,
            created_at=inv.created_at,
            updated_at=inv.updated_at,
        )
        for inv in rows
    ]


def list_intakes(db: Session) -> list[InvoiceIntakeRead]:
    """Return all intake attempts ordered by newest first."""
    rows = db.scalars(
        select(InvoiceIntake).order_by(desc(InvoiceIntake.received_at))
    ).all()
    return [InvoiceIntakeRead.model_validate(r) for r in rows]


def get_invoice_detail(db: Session, invoice_id: uuid.UUID) -> InvoiceDetailRead:
    """Fetch a single invoice with line items, reviews, and verification reasons."""
    invoice = _load_invoice_with_relations(db, invoice_id)
    if invoice is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invoice not found.",
        )
    return _build_invoice_detail(invoice)


def update_invoice_fields(
    db: Session,
    invoice_id: uuid.UUID,
    payload: InvoiceUpdateRequest,
) -> InvoiceDetailRead:
    """Apply manual corrections to an invoice and re-run deterministic verification."""
    invoice = _load_invoice_with_relations(db, invoice_id)
    if invoice is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invoice not found.",
        )

    before_snapshot = {
        "invoice_number": invoice.invoice_number,
        "currency": invoice.currency,
        "subtotal": str(invoice.subtotal),
        "tax_amount": str(invoice.tax_amount),
        "total_amount": str(invoice.total_amount),
    }

    if payload.invoice_number is not None:
        invoice.invoice_number = payload.invoice_number.strip()
        invoice.normalized_invoice_number = normalize_invoice_number(invoice.invoice_number)
    if payload.invoice_date is not None:
        invoice.invoice_date = payload.invoice_date
    if payload.due_date is not None:
        invoice.due_date = payload.due_date
    if payload.currency is not None:
        invoice.currency = payload.currency.upper()
    if payload.subtotal is not None:
        invoice.subtotal = payload.subtotal
    if payload.tax_amount is not None:
        invoice.tax_amount = payload.tax_amount
    if payload.total_amount is not None:
        invoice.total_amount = payload.total_amount

    if payload.line_items is not None:
        for existing in list(invoice.line_items):
            db.delete(existing)
        db.flush()
        for item in payload.line_items:
            db.add(
                InvoiceLineItem(
                    invoice_id=invoice.id,
                    description=item.description,
                    quantity=item.quantity,
                    unit_price=item.unit_price,
                    tax_amount=item.tax_amount,
                    line_total=item.line_total,
                )
            )
        invoice.line_items_signature = compute_line_items_signature(payload.line_items)

    db.flush()
    db.refresh(invoice)
    extracted = ExtractedInvoiceData(
        vendor_name=invoice.supplier.legal_name if invoice.supplier else None,
        invoice_number=invoice.invoice_number,
        invoice_date=invoice.invoice_date,
        due_date=invoice.due_date,
        currency=invoice.currency,
        subtotal=invoice.subtotal,
        tax_amount=invoice.tax_amount,
        total_amount=invoice.total_amount,
        line_items=[
            InvoiceLineItemInput(
                description=li.description,
                quantity=li.quantity,
                unit_price=li.unit_price,
                tax_amount=li.tax_amount,
                line_total=li.line_total,
            )
            for li in invoice.line_items
        ],
    )
    verification = verify_invoice_data(extracted, supplier=invoice.supplier)
    invoice.verification_status = verification.verification_status

    actor = _get_or_create_user(
        db,
        email=payload.actor_email,
        full_name="Council Clerk",
        role=UserRole.CLERK,
    )
    _append_audit_log(
        db,
        entity_type="invoice",
        entity_id=invoice.id,
        action="INVOICE_CORRECTED",
        actor_user_id=actor.id,
        before_data=before_snapshot,
        after_data={
            "invoice_number": invoice.invoice_number,
            "currency": invoice.currency,
            "subtotal": str(invoice.subtotal),
            "tax_amount": str(invoice.tax_amount),
            "total_amount": str(invoice.total_amount),
            "verification_status": invoice.verification_status.value,
        },
        reason=payload.reason,
    )
    db.commit()

    reloaded = _load_invoice_with_relations(db, invoice.id)
    assert reloaded is not None
    return _build_invoice_detail(reloaded, verification.reasons)


def submit_invoice_review(
    db: Session,
    invoice_id: uuid.UUID,
    payload: InvoiceReviewCreate,
) -> InvoiceReviewRead:
    """Record a human review decision and update invoice lifecycle status."""
    invoice = db.scalar(select(Invoice).where(Invoice.id == invoice_id))
    if invoice is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invoice not found.",
        )

    reviewer = _get_or_create_user(
        db,
        email=payload.reviewer_email,
        full_name=payload.reviewer_name,
        role=UserRole.SUPERVISOR,
    )

    # Maker-checker safeguard: prevent the user who made the last material correction
    # from approving the same invoice.
    if payload.decision == ReviewDecision.APPROVED:
        last_correction = db.scalar(
            select(AuditLog)
            .where(
                AuditLog.entity_type == "invoice",
                AuditLog.entity_id == invoice.id,
                AuditLog.action == "INVOICE_CORRECTED",
            )
            .order_by(desc(AuditLog.created_at))
        )
        if last_correction and last_correction.actor_user_id == reviewer.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Maker-checker policy prevents a user from approving their own correction.",
            )

    review = InvoiceReview(
        invoice_id=invoice.id,
        reviewer_user_id=reviewer.id,
        decision=payload.decision,
        comments=payload.comments,
    )
    db.add(review)

    previous_lifecycle = invoice.lifecycle_status
    if payload.decision == ReviewDecision.APPROVED:
        invoice.lifecycle_status = InvoiceLifecycleStatus.APPROVED
    elif payload.decision == ReviewDecision.REJECTED:
        invoice.lifecycle_status = InvoiceLifecycleStatus.VOID
    elif payload.decision == ReviewDecision.RETURNED_FOR_CORRECTION:
        invoice.lifecycle_status = InvoiceLifecycleStatus.IN_REVIEW

    _append_audit_log(
        db,
        entity_type="invoice",
        entity_id=invoice.id,
        action="INVOICE_REVIEWED",
        actor_user_id=reviewer.id,
        before_data={"lifecycle_status": previous_lifecycle.value},
        after_data={
            "decision": payload.decision.value,
            "lifecycle_status": invoice.lifecycle_status.value,
        },
        reason=payload.comments,
    )
    db.commit()
    db.refresh(review)
    return InvoiceReviewRead.model_validate(review)
