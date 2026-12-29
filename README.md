# SmartDocs — AI-Assisted Invoice Extraction and Verification System

City council invoice-processing MVP built with FastAPI, PostgreSQL (Neon), synchronous SQLAlchemy 2.0, Alembic, PyMuPDF, and React + TypeScript.

## Architecture

- **Backend (`backend/`):**
  - `app/api/routes/` — Thin HTTP routes (`/`, `/health`, `/health/db`, `/api/v1/invoices/*`).
  - `app/services/` — PDF validation & PyMuPDF text extraction (`pdf_extractor.py`), deterministic structured parser (`invoice_parser.py`), deterministic verification engine (`verification.py`), and intake/invoice/review persistence (`invoice_service.py`).
  - `app/models/` — 9 SQLAlchemy 2.0 ORM models (`User`, `Supplier`, `Invoice`, `InvoiceLineItem`, `InvoiceIntake`, `InvoiceDuplicateMatch`, `AuditLog`, `InvoiceReview`, `InvoiceExport`).
  - `app/schemas/` — Pydantic v2 request/response schemas.
  - `alembic/` — PostgreSQL schema migrations.
- **Frontend (`frontend/`):**
  - React + TypeScript + Vite UI for uploading PDFs, viewing extracted fields & verification reason codes, correcting fields, and submitting human review decisions.

## Setup & Running

### 1. Environment Variables

Copy `.env.example` to `.env` (or use `.env.local` populated by `neon init` / `neon checkout dev --create`) and ensure `DATABASE_URL` points to your PostgreSQL instance. Never commit `.env` or `.env.local`.

### 2. Backend (FastAPI + Alembic)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

API docs are available at `http://localhost:8000/docs`.

### 3. Frontend (React + TypeScript)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

### 4. Running Automated Tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

Tests run against the configured database using savepoint-isolated transactions that roll back cleanly after each test.

## Demo Workflow

1. Start the backend (`uvicorn app.main:app --reload`) and frontend (`npm run dev`).
2. Upload a text-based PDF invoice in the **Upload Invoice PDF** panel.
3. Inspect extracted fields, line items, and deterministic verification reason codes (`passed`, `needs_review`, or `invalid`).
4. Upload the same PDF again to observe exact-file SHA-256 duplicate quarantine (`duplicate_quarantined` intake linked to the original upload).
5. Correct any extracted fields in **Correct Extracted Fields** and re-verify.
6. Submit a human review decision (`approved`, `returned_for_correction`, or `rejected`) in **Record Human Review** (maker-checker prevents a user from approving their own correction).

## Assumptions & Known Limitations

- **Hybrid PDF Extraction (PyMuPDF + OpenOCRv2):**
  - **Digital PDFs (Primary Path):** Pages with sufficient selectable text (`MIN_NATIVE_TEXT_CHARS=30`) are extracted with PyMuPDF (`extraction_method="pymupdf"`) with `pdfplumber` secondary table/layout extraction, without invoking OCR.
  - **Scanned / Image-Only PDFs (OCR Fallback):** Pages without sufficient native text are rendered to RGB (`OCR_DPI=200`) and processed via `openocr-python==0.2.0` (`OpenOCRv2` using the ONNX Runtime CPU backend: `backend="onnx"`, `use_gpu=False`, `reading_order="layout"`). Mixed documents produce `extraction_method="hybrid"`.
  - **Approved Supplier Master:** Suppliers are stored separately in `suppliers` (`APPROVED`, `PENDING`, `BLOCKED`) and matched by `supplier_code`, `tax_registration_number`, or normalized `legal_name`. An `APPROVED` supplier never auto-approves an invoice, and invoices never auto-create or auto-approve supplier records.
  - **First-Run Model Download:** `OpenOCRv2` is initialized lazily on the first scanned page and reused across requests. On first OCR run, `openocr-python` downloads its ONNX detection and recognition weights into the local HuggingFace/ModelScope cache; subsequent runs work offline from cache.
  - **OCR Installation:** `pip install openocr-python==0.2.0` (no PyTorch or GPU drivers required).
  - **Configurable Limits:** `OCR_ENABLED`, `OCR_MAX_PAGES` (default `20`), `OCR_DPI` (default `200`), and `OCR_TIMEOUT_SECONDS` (default `30.0`).
  - **OCR Accuracy & Human Review:** OCR output can contain character misreads on low-contrast or skewed scans. OCR never bypasses deterministic verification and never auto-approves invoices; missing or mismatched fields remain flagged for human review.
- **Supported Document Formats:** `.pdf` files up to 10 MB (`%PDF-` header validated). Standalone `.png`/`.jpg` uploads are not yet exposed on `/api/v1/invoices/upload`.
- **Deterministic parsing:** Structured extraction relies on labeled field patterns and tabular line-item rows without LLM/RAG guessing; missing fields remain `None` and are flagged for review.
- **MVP auth & RBAC:** Reviewer/clerk identity is passed via email/name in the MVP review/correction forms rather than full JWT/session authentication.
- **Protected banking data:** `suppliers.approved_bank_details` is unused/empty in the MVP pending envelope-encryption implementation.
- **Append-only audit logs:** `audit_logs` is insert-only in the service layer; production deployments should also restrict `UPDATE`/`DELETE` privileges at the PostgreSQL role level.
- **CSV export:** The `invoice_exports` table is modeled, but the batch CSV export endpoint/storage integration is deferred to a later phase.

## Submission Documentation

- [Verification Log](docs/VERIFICATION_LOG.md)
- [Questions, Assumptions & Discovery Q&A](docs/QUESTIONS_AND_ASSUMPTIONS.md)
- [3–5 Minute Demo Script](docs/DEMO_SCRIPT.md)
- Synthetic Test Invoices: `demo_invoices/` (synthetic test data only)
