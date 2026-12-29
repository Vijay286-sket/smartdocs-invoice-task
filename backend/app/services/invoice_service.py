"""Invoice upload, checking, correction and human review."""

import hashlib
import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import desc, select, text
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings
from app.models.audit_log import AuditLog
from app.models.document import InvoiceDocument
from app.models.duplicate_match import InvoiceDuplicateMatch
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
    DuplicateMatchRead,
    ExtractedInvoiceData,
    InvoiceDetailRead,
    InvoiceIntakeRead,
    InvoiceLineItemInput,
    InvoiceRead,
    InvoiceReviewCreate,
    InvoiceReviewRead,
    InvoiceUpdateRequest,
    MatchedInvoiceRead,
    UploadInvoiceResponse,
    VerificationReason,
    VerificationResult,
)
from app.services.duplicate_service import evaluate_duplicates, find_related, link_revision
from app.services.invoice_parser import parse_invoice_text
from app.services.llm_service import apply_llm_second_reader
from app.services.pdf_extractor import PDFValidationError, extract_pdf_text, validate_upload
from app.services.supplier_service import (
    bank_fingerprint,
    match_supplier,
    normalize_supplier_name,
    normalize_tax_id,
)
from app.services.verification import (
    compute_line_items_signature,
    normalize_invoice_number,
    verify_invoice_data,
)


def _get_or_create_user(
    db: Session,
    email: str,
    full_name: str,
    role: UserRole = UserRole.SUPERVISOR,
) -> User:
    """Find or create a reviewer/actor user for MVP workflow tracking."""
    email = email.strip().lower()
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


def _extracted_from(invoice: Invoice) -> ExtractedInvoiceData:
    """Rebuild the checked fields from the stored invoice."""
    return ExtractedInvoiceData(
        vendor_name=invoice.vendor_name,
        vendor_tax_id=invoice.vendor_tax_id,
        supplier_code=invoice.extraction_meta.get("supplier_code"),
        invoice_number=invoice.invoice_number,
        invoice_date=invoice.invoice_date,
        due_date=invoice.due_date,
        currency=invoice.currency,
        subtotal=invoice.subtotal,
        tax_amount=invoice.tax_amount,
        total_amount=invoice.total_amount,
        is_credit_note=bool(invoice.extraction_meta.get("is_credit_note")),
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


def _supplier_cluster_key(supplier: Supplier | None, data: ExtractedInvoiceData) -> str | None:
    """Group invoices by supplier ID, else tax ID, else name. Never by bank details."""
    if supplier is not None:
        return f"sup:{supplier.id}"
    if normalize_tax_id(data.vendor_tax_id):
        return f"tax:{normalize_tax_id(data.vendor_tax_id)}"
    name = normalize_supplier_name(data.vendor_name)
    return f"name:{hashlib.sha256(name.encode()).hexdigest()[:16]}" if name else None


def _bank_reason(invoice: Invoice, supplier: Supplier | None) -> VerificationReason | None:
    if invoice.bank_fingerprint is None or supplier is None:
        return None
    approved = (supplier.approved_bank_details or {}).get("fingerprint")
    if approved == invoice.bank_fingerprint:
        return None
    message = (
        "Bank details differ from the approved supplier record. Confirm using contact details "
        "already on file, not the ones printed on this invoice."
        if approved
        else "The invoice shows bank details, but none are approved for this supplier to compare with."
    )
    return VerificationReason(code="REV_BANK_CHANGE", severity="warning", message=message)


def _extraction_reasons(meta: dict[str, Any], settings: Settings) -> list[VerificationReason]:
    """Turn doubts about the reading itself into findings."""
    reasons: list[VerificationReason] = []

    def warn(code: str, message: str) -> None:
        reasons.append(VerificationReason(code=code, severity="warning", message=message))

    confidence = meta.get("ocr_confidence")
    if confidence is not None and confidence < settings.OCR_MIN_CONFIDENCE:
        warn("REV_OCR_LOW", f"Poor scan: text was read with {confidence:.0%} confidence. Check every field.")
    if meta.get("warnings"):
        warn("REV_OCR_LOW", "Part of the document was not read: " + " ".join(meta["warnings"]))
    if meta.get("ai_filled"):
        fields = ", ".join(f.replace("_", " ") for f in meta["ai_filled"])
        warn("REV_AI_FILLED", f"Read by AI, not by the rules: {fields}. Compare with the document.")
    for name, value in (meta.get("ai_disputed") or {}).items():
        warn("REV_AI_DISAGREES", f"AI read {name.replace('_', ' ')} as {value}. Check the document.")
    if meta.get("legacy"):
        warn(
            "REV_LEGACY_RECORD",
            "Processed by an earlier version with weaker checks. Compare every field with the original invoice.",
        )
    return reasons


def _evaluate(db: Session, invoice: Invoice, settings: Settings) -> VerificationResult:
    """Run every check on the stored invoice and save the result with it."""
    data = _extracted_from(invoice)
    supplier, mismatch = match_supplier(
        db,
        supplier_code=data.supplier_code,
        tax_id=data.vendor_tax_id,
        vendor_name=data.vendor_name,
    )
    invoice.supplier = supplier
    invoice.supplier_cluster_key = _supplier_cluster_key(supplier, data)
    invoice.normalized_invoice_number = normalize_invoice_number(data.invoice_number) or None
    invoice.line_items_signature = compute_line_items_signature(data.line_items)
    db.flush()

    extra = _extraction_reasons(invoice.extraction_meta, settings)
    bank_reason = _bank_reason(invoice, supplier)
    if bank_reason:
        extra.append(bank_reason)
    extra.extend(evaluate_duplicates(db, invoice))

    result = verify_invoice_data(
        data,
        supplier=supplier,
        supplier_identity_mismatch=mismatch,
        supplier_matched_by_name_only=bool(
            supplier
            and supplier.tax_registration_number
            and not data.vendor_tax_id
            and not data.supplier_code
        ),
        extra_reasons=extra,
    )
    invoice.verification_status = result.verification_status
    invoice.verification_reasons = [r.model_dump() for r in result.reasons]
    db.flush()
    return result


def _reevaluate_open(db: Session, invoices: list[Invoice], settings: Settings) -> None:
    """Refresh other undecided invoices whose duplicate findings may have changed."""
    for other in invoices:
        if other.lifecycle_status == InvoiceLifecycleStatus.IN_REVIEW:
            _evaluate(db, other, settings)


def _lock_invoice_decisions(db: Session) -> None:
    """Serialize duplicate checks and decisions until commit.

    Without this, two copies processed at the same moment would not see each other.
    """
    db.execute(text("SELECT pg_advisory_xact_lock(724001)"))


def _invoice_fields(invoice: Invoice) -> dict[str, Any]:
    return dict(
        id=invoice.id,
        supplier_id=invoice.supplier_id,
        supplier_name=invoice.supplier.legal_name if invoice.supplier else None,
        vendor_name=invoice.vendor_name,
        invoice_number=invoice.invoice_number,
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
    )


def _get_invoice_or_404(db: Session, invoice_id: uuid.UUID) -> Invoice:
    invoice = db.scalar(
        select(Invoice)
        .options(
            selectinload(Invoice.supplier),
            selectinload(Invoice.line_items),
            selectinload(Invoice.reviews),
            selectinload(Invoice.duplicate_matches).selectinload(
                InvoiceDuplicateMatch.candidate_invoice
            ),
        )
        .where(Invoice.id == invoice_id)
        .execution_options(populate_existing=True)
    )
    if invoice is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Invoice not found.")
    return invoice


def get_invoice_detail(db: Session, invoice_id: uuid.UUID) -> InvoiceDetailRead:
    """Return an invoice with the findings that were saved when it was last checked."""
    invoice = _get_invoice_or_404(db, invoice_id)
    matches = []
    for match in invoice.duplicate_matches:
        read = DuplicateMatchRead.model_validate(match)
        read.candidate = MatchedInvoiceRead.model_validate(match.candidate_invoice)
        matches.append(read)
    has_document = db.scalar(
        select(InvoiceDocument.sha256).where(InvoiceDocument.sha256 == invoice.document_sha256)
    )
    return InvoiceDetailRead(
        **_invoice_fields(invoice),
        vendor_tax_id=invoice.vendor_tax_id,
        extraction_meta=invoice.extraction_meta,
        has_document=has_document is not None,
        line_items=invoice.line_items,
        reviews=invoice.reviews,
        duplicate_matches=matches,
        verification_reasons=invoice.verification_reasons,
    )


def get_invoice_document(db: Session, invoice_id: uuid.UUID) -> InvoiceDocument:
    """Return the original uploaded file."""
    invoice = _get_invoice_or_404(db, invoice_id)
    document = db.get(InvoiceDocument, invoice.document_sha256)
    if document is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, detail="The original file is not stored for this invoice."
        )
    return document


def _quarantine_repeat(
    db: Session, prior: InvoiceIntake, sha256: str, filename: str
) -> UploadInvoiceResponse:
    """Log a byte-identical repeat and link it to the original instead of creating an invoice."""
    intake = InvoiceIntake(
        document_sha256=sha256,
        original_filename=filename,
        invoice_id=prior.invoice_id,
        duplicate_of_intake_id=prior.id,
        intake_status=IntakeStatus.DUPLICATE_QUARANTINED,
    )
    db.add(intake)
    db.flush()
    _append_audit_log(
        db,
        entity_type="invoice_intake",
        entity_id=intake.id,
        action="DUPLICATE_INTAKE_DETECTED",
        after_data={
            "document_sha256": sha256,
            "duplicate_of_intake_id": str(prior.id),
            "linked_invoice_id": str(prior.invoice_id),
        },
    )
    db.commit()
    return UploadInvoiceResponse(
        intake=InvoiceIntakeRead.model_validate(intake),
        invoice=get_invoice_detail(db, prior.invoice_id),
        verification=VerificationResult(
            verification_status=InvoiceVerificationStatus.INVALID,
            reasons=[
                VerificationReason(
                    code="ERR_DUP_SUBMISSION",
                    severity="error",
                    message=f"This exact file was already uploaded as '{prior.original_filename}'.",
                )
            ],
        ),
        is_duplicate=True,
        message="Exact duplicate file; quarantined and linked to the original upload.",
    )


def _find_prior_intake(db: Session, sha256: str) -> InvoiceIntake | None:
    """Find an earlier upload that produced an invoice. Failed uploads may be retried."""
    return db.scalar(
        select(InvoiceIntake)
        .where(InvoiceIntake.document_sha256 == sha256, InvoiceIntake.invoice_id.is_not(None))
        .order_by(InvoiceIntake.received_at.asc())
    )


def process_invoice_upload(
    db: Session, *, content: bytes, filename: str, settings: Settings
) -> UploadInvoiceResponse:
    """Read, check and store an uploaded invoice."""
    try:
        sha256, media_type = validate_upload(content, settings.MAX_UPLOAD_BYTES)
    except PDFValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    prior = _find_prior_intake(db, sha256)
    if prior is not None:
        return _quarantine_repeat(db, prior, sha256, filename)
    db.commit()  # Do not hold a transaction open during slow OCR.

    extraction = extract_pdf_text(
        content,
        ocr_enabled=settings.OCR_ENABLED,
        min_native_chars=settings.MIN_NATIVE_TEXT_CHARS,
        ocr_max_pages=settings.OCR_MAX_PAGES,
        ocr_dpi=settings.OCR_DPI,
        ocr_timeout_seconds=settings.OCR_TIMEOUT_SECONDS,
    )
    meta: dict[str, Any] = {
        "method": extraction.extraction_method,
        "pages": extraction.page_count,
        "pages_ocr": extraction.pages_ocr,
        "ocr_confidence": extraction.ocr_confidence,
        "warnings": extraction.extraction_warnings,
    }
    if not extraction.success:
        code = extraction.error_code or "EXTRACTION_FAILED"
        message = extraction.error_message or "Text extraction failed."
        intake = InvoiceIntake(
            document_sha256=sha256,
            original_filename=filename,
            invoice_id=None,
            intake_status=IntakeStatus.PROCESSING_FAILED,
        )
        db.add(intake)
        db.flush()
        _append_audit_log(
            db,
            entity_type="invoice_intake",
            entity_id=intake.id,
            action="EXTRACTION_FAILED",
            after_data={"error_code": code, "error_message": message, **meta},
        )
        db.commit()
        return UploadInvoiceResponse(
            intake=InvoiceIntakeRead.model_validate(intake),
            verification=VerificationResult(
                verification_status=InvoiceVerificationStatus.INVALID,
                reasons=[VerificationReason(code=code, severity="error", message=message)],
            ),
            message=message,
        )

    data = parse_invoice_text(
        extraction.text,
        layout_hash=extraction.layout_hash,
        tables=extraction.tables,
        row_text=extraction.row_text,
    )
    meta |= apply_llm_second_reader(data, extraction.text, settings)
    meta |= {"supplier_code": data.supplier_code, "is_credit_note": data.is_credit_note}

    _lock_invoice_decisions(db)
    prior = _find_prior_intake(db, sha256)
    if prior is not None:  # The same file finished processing while this copy was being read.
        return _quarantine_repeat(db, prior, sha256, filename)

    if db.get(InvoiceDocument, sha256) is None:
        db.add(InvoiceDocument(sha256=sha256, media_type=media_type, content=content))
    invoice = Invoice(
        vendor_name=data.vendor_name[:255] if data.vendor_name else None,
        vendor_tax_id=data.vendor_tax_id[:64] if data.vendor_tax_id else None,
        invoice_number=data.invoice_number,
        invoice_date=data.invoice_date,
        due_date=data.due_date,
        currency=data.currency,
        subtotal=data.subtotal,
        tax_amount=data.tax_amount,
        total_amount=data.total_amount,
        document_sha256=sha256,
        layout_hash=data.layout_hash,
        bank_fingerprint=bank_fingerprint(
            data.bank_account, data.bank_routing, settings.BANK_FINGERPRINT_KEY
        ),
        extraction_meta=meta,
        verification_reasons=[],
        lifecycle_status=InvoiceLifecycleStatus.IN_REVIEW,
        verification_status=InvoiceVerificationStatus.NEEDS_REVIEW,
        invoice_group_id=uuid.uuid4(),
        revision_seq=1,
        line_items=[InvoiceLineItem(**item.model_dump()) for item in data.line_items],
    )
    intake = InvoiceIntake(
        document_sha256=sha256,
        original_filename=filename,
        invoice=invoice,
        intake_status=IntakeStatus.COMPLETED,
    )
    db.add_all([invoice, intake])
    db.flush()

    result = _evaluate(db, invoice, settings)
    link_revision(db, invoice)
    _reevaluate_open(db, find_related(db, invoice), settings)
    _append_audit_log(
        db,
        entity_type="invoice",
        entity_id=invoice.id,
        action="INVOICE_EXTRACTED_AND_VERIFIED",
        after_data={
            "verification_status": result.verification_status.value,
            "reason_codes": [r.code for r in result.reasons],
            **meta,
        },
    )
    db.commit()
    return UploadInvoiceResponse(
        intake=InvoiceIntakeRead.model_validate(intake),
        invoice=get_invoice_detail(db, invoice.id),
        verification=result,
        message="Invoice uploaded, extracted, and verified.",
    )


def list_invoices(db: Session) -> list[InvoiceRead]:
    """Return all invoices, newest first."""
    rows = db.scalars(
        select(Invoice).options(selectinload(Invoice.supplier)).order_by(desc(Invoice.created_at))
    )
    return [InvoiceRead(**_invoice_fields(invoice)) for invoice in rows]


def list_intakes(db: Session) -> list[InvoiceIntakeRead]:
    """Return all upload attempts, newest first."""
    rows = db.scalars(select(InvoiceIntake).order_by(desc(InvoiceIntake.received_at)))
    return [InvoiceIntakeRead.model_validate(r) for r in rows]


_EDITABLE = (
    "vendor_name", "vendor_tax_id", "invoice_number", "invoice_date", "due_date",
    "currency", "subtotal", "tax_amount", "total_amount",
)


def _snapshot(invoice: Invoice) -> dict[str, Any]:
    """Record the editable values for the audit log."""
    values = {name: getattr(invoice, name) for name in _EDITABLE}
    return {k: None if v is None else str(v) for k, v in values.items()} | {
        "verification_status": invoice.verification_status.value,
        "line_items": [
            f"{li.description} | {li.quantity} | {li.unit_price} | {li.tax_amount} | {li.line_total}"
            for li in invoice.line_items
        ],
    }


def update_invoice_fields(
    db: Session, invoice_id: uuid.UUID, payload: InvoiceUpdateRequest, settings: Settings
) -> InvoiceDetailRead:
    """Apply a person's corrections and run every check again."""
    _lock_invoice_decisions(db)
    invoice = _get_invoice_or_404(db, invoice_id)
    if invoice.lifecycle_status != InvoiceLifecycleStatus.IN_REVIEW:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=f"This invoice is {invoice.lifecycle_status.value} and can no longer be edited. "
            "An approved invoice must first be returned for correction.",
        )

    before = _snapshot(invoice)
    related_before = find_related(db, invoice)
    changes = payload.model_dump(exclude_unset=True, include=set(_EDITABLE))
    for name, value in changes.items():
        if isinstance(value, str):
            value = value.strip() or None
        if name == "currency" and value:
            value = value.upper()
        setattr(invoice, name, value)
    corrected = set(changes)
    if payload.line_items is not None:
        invoice.line_items = [InvoiceLineItem(**item.model_dump()) for item in payload.line_items]
        corrected.add("line_items")

    # A field a person has set no longer carries doubts about how it was read.
    meta = dict(invoice.extraction_meta)
    meta["ai_filled"] = [f for f in meta.get("ai_filled") or [] if f not in corrected]
    meta["ai_disputed"] = {
        k: v for k, v in (meta.get("ai_disputed") or {}).items() if k not in corrected
    }
    invoice.extraction_meta = meta
    db.flush()

    _evaluate(db, invoice, settings)
    link_revision(db, invoice)
    related = {i.id: i for i in [*related_before, *find_related(db, invoice)]}
    _reevaluate_open(db, list(related.values()), settings)

    actor = _get_or_create_user(
        db, email=payload.actor_email, full_name="Council Clerk", role=UserRole.CLERK
    )
    _append_audit_log(
        db,
        entity_type="invoice",
        entity_id=invoice.id,
        action="INVOICE_CORRECTED",
        actor_user_id=actor.id,
        before_data=before,
        after_data=_snapshot(invoice),
        reason=payload.reason,
    )
    db.commit()
    return get_invoice_detail(db, invoice_id)


def _check_can_approve(
    db: Session, invoice: Invoice, reviewer: User, comments: str | None, settings: Settings
) -> None:
    """Raise unless this person may approve this invoice right now."""
    corrected_by_reviewer = db.scalar(
        select(AuditLog.id)
        .where(
            AuditLog.entity_type == "invoice",
            AuditLog.entity_id == invoice.id,
            AuditLog.action == "INVOICE_CORRECTED",
            AuditLog.actor_user_id == reviewer.id,
        )
        .limit(1)
    )
    if corrected_by_reviewer:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="Maker-checker policy prevents a user from approving their own correction.",
        )

    # Check again now: a copy may have been approved since this invoice was last checked.
    result = _evaluate(db, invoice, settings)
    if result.verification_status == InvoiceVerificationStatus.INVALID:
        problems = " ".join(r.message for r in result.reasons if r.severity == "error")
        db.commit()  # Keep the refreshed findings.
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail=f"This invoice cannot be approved. {problems}"
        )
    if result.verification_status == InvoiceVerificationStatus.NEEDS_REVIEW and not comments:
        db.commit()
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="This invoice has open warnings. Add a comment that says how you resolved them.",
        )


def submit_invoice_review(
    db: Session, invoice_id: uuid.UUID, payload: InvoiceReviewCreate, settings: Settings
) -> InvoiceReviewRead:
    """Record a person's decision and move the invoice on."""
    _lock_invoice_decisions(db)
    invoice = _get_invoice_or_404(db, invoice_id)
    previous = invoice.lifecycle_status
    reopening = (
        previous == InvoiceLifecycleStatus.APPROVED
        and payload.decision == ReviewDecision.RETURNED_FOR_CORRECTION
    )
    if previous != InvoiceLifecycleStatus.IN_REVIEW and not reopening:
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail=f"This invoice is already {previous.value}."
        )

    comments = (payload.comments or "").strip() or None
    reviewer = _get_or_create_user(
        db, email=payload.reviewer_email, full_name=payload.reviewer_name, role=UserRole.SUPERVISOR
    )
    if payload.decision == ReviewDecision.APPROVED:
        _check_can_approve(db, invoice, reviewer, comments, settings)
    related = find_related(db, invoice)

    review = InvoiceReview(
        invoice_id=invoice.id,
        reviewer_user_id=reviewer.id,
        decision=payload.decision,
        comments=comments,
    )
    db.add(review)
    invoice.lifecycle_status = {
        ReviewDecision.APPROVED: InvoiceLifecycleStatus.APPROVED,
        ReviewDecision.REJECTED: InvoiceLifecycleStatus.VOID,
        ReviewDecision.RETURNED_FOR_CORRECTION: InvoiceLifecycleStatus.IN_REVIEW,
    }[payload.decision]
    db.flush()

    if payload.decision == ReviewDecision.APPROVED:
        # Only one version of an invoice may stay payable.
        for other in related:
            if (
                other.invoice_group_id == invoice.invoice_group_id
                and other.lifecycle_status
                in (InvoiceLifecycleStatus.IN_REVIEW, InvoiceLifecycleStatus.APPROVED)
            ):
                _append_audit_log(
                    db,
                    entity_type="invoice",
                    entity_id=other.id,
                    action="INVOICE_SUPERSEDED",
                    actor_user_id=reviewer.id,
                    before_data={"lifecycle_status": other.lifecycle_status.value},
                    after_data={"superseded_by": str(invoice.id)},
                )
                other.lifecycle_status = InvoiceLifecycleStatus.SUPERSEDED
        db.flush()
    _reevaluate_open(db, related, settings)

    _append_audit_log(
        db,
        entity_type="invoice",
        entity_id=invoice.id,
        action="INVOICE_REVIEWED",
        actor_user_id=reviewer.id,
        before_data={"lifecycle_status": previous.value},
        after_data={
            "decision": payload.decision.value,
            "lifecycle_status": invoice.lifecycle_status.value,
        },
        reason=comments,
    )
    db.commit()
    db.refresh(review)
    return InvoiceReviewRead.model_validate(review)
