# SmartDocs — 3–5 Minute Demo Video Script

**Target Duration:** ~4 minutes  
**Pre-requisites:** Backend running on `http://localhost:8000` (pointing to Neon `dev` branch), frontend running on `http://localhost:5173`, synthetic PDFs ready in `demo_invoices/`.

---

## 0:00 – 0:40 | Introduction & Architecture Overview
- **Show:** `README.md` or terminal/IDE view + SmartDocs UI at `http://localhost:5173`.
- **Narration:**
  > "Hi, this is SmartDocs — an AI-assisted invoice extraction and verification system built for the city council invoice-processing challenge. The stack is FastAPI, synchronous SQLAlchemy 2.0, Alembic, PostgreSQL on an isolated Neon development branch, PyMuPDF for PDF text extraction, and a React + TypeScript frontend. Importantly, no LLM is allowed to invent financial numbers or approve invoices — all arithmetic, duplicate, and required-field checks are deterministic Python rules backed by `Decimal` precision."

## 0:40 – 1:25 | Scenario 1: Upload Valid Synthetic Invoice
- **Action:** In **1. Upload Invoice PDF**, select `demo_invoices/01_synthetic_valid_invoice.pdf` and click **Upload & Verify**.
- **Point out:**
  - Intake status (`completed`), extracted invoice number (`SYN-2026-001`), currency (`AUD`), subtotal (`1100.00`), tax (`110.00`), total (`1210.00`), and the 2 extracted line items.
  - Verification reason codes (`SUPPLIER_NOT_REGISTERED` if no supplier is seeded in `dev`, or `ALL_CHECKS_PASSED` when matched to an active supplier).

## 1:25 – 2:00 | Scenario 2: Exact-File Duplicate Quarantine
- **Action:** Upload `demo_invoices/01_synthetic_valid_invoice.pdf` a second time.
- **Point out:**
  - The system computes the SHA-256 hash, preserves the repeated upload attempt in `invoice_intakes` with status `duplicate_quarantined`, links `duplicate_of_intake_id` to the original intake, and flags `EXACT_FILE_DUPLICATE` without creating a second invoice row.

## 2:00 – 2:45 | Scenario 3 & 4: Total Mismatch & Missing Fields
- **Action 1:** Upload `demo_invoices/02_synthetic_total_mismatch.pdf`.
  - **Point out:** `invalid` status with `HEADER_TOTAL_MISMATCH` (`300 + 30 != 999`) and `LINE_ITEMS_TOTAL_MISMATCH`.
- **Action 2:** Upload `demo_invoices/03_synthetic_missing_fields.pdf`.
  - **Point out:** `invalid` status with `MISSING_INVOICE_NUMBER` and `MISSING_TOTAL_AMOUNT` — missing values are never guessed.

## 2:45 – 3:15 | Scenario 5: Scanned / Empty PDF (Honest Failure)
- **Action:** Upload `demo_invoices/04_synthetic_scanned_empty.pdf`.
- **Point out:**
  - Intake status is `processing_failed` with `SCANNED_OR_EMPTY_PDF` ("OCR is not yet enabled"). We fail transparently rather than fabricating extracted text.

## 3:15 – 4:10 | Scenario 6: Correction, Maker-Checker & Supervisor Review
- **Action:** Upload `demo_invoices/05_synthetic_correction_candidate.pdf` (total `150.00` vs `100.00 + 10.00`).
- **Action:** Under **Correct Extracted Fields**, change **Total** to `110.00` (with clerk email `clerk@council.local`) and click **Save Correction & Re-Verify**.
- **Action:** Under **Record Human Review**, submit `approved` as `supervisor@council.local` with comment `"Verified after correction"`.
- **Point out:**
  - `lifecycle_status` updates to `approved`, the review is retained in **Review History** (`invoice_reviews` uses `ON DELETE RESTRICT`), and maker-checker blocks the clerk from approving their own correction.

## 4:10 – 4:30 | Closing
- **Narration:**
  > "All 6 end-to-end scenarios are also covered by automated `pytest` tests against the Neon `dev` branch, and `npm run build` passes cleanly. Thank you!"
