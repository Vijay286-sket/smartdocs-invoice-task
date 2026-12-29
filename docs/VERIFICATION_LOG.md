# SmartDocs — Verification Log

**Environment:** Neon PostgreSQL `dev` branch (`br-solitary-union-blhq7njp`), Alembic revision `8300e7416cb4` (`production` branch untouched).  
**Test Data Notice:** All PDFs in `demo_invoices/` and `backend/tests/test_invoice_workflow.py` are **synthetic test invoices** generated with PyMuPDF for reproducible verification; no real council or supplier data was used.

---

## Automated Verification Log (`pytest -v` against Neon `dev`)

| Test ID | Document | Input type | Expected result | Actual result | Status | Notes |
|---|---|---|---|---|---|---|
| `TC-01` | `valid_invoice.pdf` (synthetic, `test_1_valid_invoice_passes_verification`) | Digital PDF | Extract fields & line items; `verification_status=passed` | `200 OK`; `intake_status=completed`; `verification_status=passed`; `total_amount=1210.0000`; 2 line items persisted | **Pass** | Active supplier seeded inside rolled-back test transaction |
| `TC-05` | `dup_test.pdf` / `dup_test_copy.pdf` (synthetic, `test_2_exact_file_duplicate_is_quarantined`) | Digital PDF (exact repeat) | Quarantine repeat intake, link to original, `ERR_DUP_SUBMISSION` | `200 OK`; `is_duplicate=true`; `intake_status=duplicate_quarantined`; `duplicate_of_intake_id` & `invoice_id` linked; `ERR_DUP_SUBMISSION` | **Pass** | Preserves every upload attempt in `invoice_intakes` |
| `TC-04` | `mismatch.pdf` (synthetic, `test_3_total_mismatch_fails_arithmetic_check`) | Digital PDF | Detect arithmetic mismatch -> `invalid` (`ERR_TOTAL_MISMATCH`) | `200 OK`; `verification_status=invalid`; `ERR_TOTAL_MISMATCH` returned for header & line-item totals | **Pass** | Uses exact `Decimal` arithmetic (`±0.01` tolerance) |
| `TC-03` / `TC-08` | `missing_fields.pdf` (synthetic, `test_4_missing_required_fields_flagged`) | Digital PDF (missing invoice # & total, unknown supplier) | Flag missing mandatory fields (`REV_MISSING_FIELD`) & unknown supplier (`REV_NEW_SUPPLIER`) without inventing values | `200 OK`; `verification_status=invalid`; `REV_MISSING_FIELD` and `REV_NEW_SUPPLIER` returned | **Pass** | Missing values never fabricated |
| `TC-02` / `TC-09` | `scanned_empty.pdf` (synthetic, `test_5_scanned_or_empty_pdf_returns_clear_failure`) | Blank / image-only PDF | Fail extraction honestly without fake OCR (`processing_failed`, `SCANNED_OR_EMPTY_PDF`) | `200 OK`; `intake_status=processing_failed`; `invoice=None`; `SCANNED_OR_EMPTY_PDF` | **Pass** | OpenOCR not yet integrated; honest failure path verified |
| `TC-07` / Review | `review_flow.pdf` (synthetic, `test_6_manual_correction_and_human_review_workflow`) | Digital PDF (corrected + reviewed) | Clerk correction re-verifies to `passed`; maker-checker blocks self-approval (`400`); supervisor approves (`approved`) | `PATCH 200` (`passed`); clerk self-approve `400`; supervisor `POST /reviews` `200` (`approved`); `len(reviews)=1` | **Pass** | Maker-checker enforced in backend service layer |

---

## Frontend Build & Live Server Notes

- **Frontend Build (`npm --prefix frontend run build`):** `tsc -b && vite build` passed (`0` errors).
- **Live Browser Automation:** Blocked in this environment because Chrome remote debugging (`DevToolsActivePort`) was not enabled; interactive browser clicks were not executed via Chrome DevTools.
