# SmartDocs — Questions, Assumptions & Discovery Q&A

> **Note:** Discovery responses below are **simulated scenario assumptions** from *SmartDocs — Invoice Processing PRD & Discovery (v1.1)* for the challenge and are **not** verified confirmations from a real city council.

---

## 1. Client Discovery Meeting — Questions and Answers (Simulated Scenario)

1. **Q1. How many invoices does the accounts team process?**  
   **Client:** Approximately 300–500 supplier invoices per week. The system should support normal weekly volume and occasional bulk uploads.
2. **Q2. What document formats arrive?**  
   **Client:** Mostly digitally generated PDFs, but scanned PDFs and image files are also received. Some invoices contain multiple pages. Credit notes may also arrive.
3. **Q3. How are invoices received today?**  
   **Client:** Mainly through a shared accounts email inbox. Staff download documents and process them manually.
4. **Q4. What happens after manual extraction?**  
   **Client:** A clerk enters invoice information into the existing finance/payment system. Another employee reviews the record before payment.
5. **Q5. Does the MVP need to make payments?**  
   **Client:** No. It must not execute payments. It should prepare a reliable staging record and provide a CSV export for the existing process.
6. **Q6. Is direct ERP integration required?**  
   **Client:** Not for the prototype. CSV export is sufficient. API integration can be considered later after sandbox access and security approval.
7. **Q7. Which invoice fields are mandatory?**  
   **Client:** Supplier identity, invoice number, invoice date, line items, quantities, unit prices, subtotal, tax, total, and currency. Tax registration number is important for supplier verification.
8. **Q8. Are due date and purchase order number always present?**  
   **Client:** No. Due date may be omitted, and a PO number is only applicable for some purchases. Their absence should not automatically invalidate an invoice.
9. **Q9. What does the supplier master contain?**  
   **Client:** Supplier ID, legal name, tax ID, approved bank details, and supplier status such as Active, On Hold, Inactive, or Blocked.
10. **Q10. How should supplier matching work?**  
    **Client:** Prefer supplier ID or tax ID. Name and address similarity can help suggest a match, but it must not independently approve a supplier.
11. **Q11. What if the supplier is not in the master?**  
    **Client:** Route it for procurement/onboarding review. The application must not automatically create a supplier or approve the invoice.
12. **Q12. What if the invoice bank details differ from the approved supplier record?**  
    **Client:** Stop normal approval and send it for independent verification. Do not update the supplier master automatically.
13. **Q13. How should bank changes be verified?**  
    **Client:** Verify using previously approved supplier contact details, not contact information printed on the new invoice.
14. **Q14. What kinds of duplicates are a concern?**  
    **Client:** The same file may be uploaded twice, or an invoice may be resubmitted with a different scan/layout. A corrected invoice can reuse the same invoice number.
15. **Q15. Should invoice number be unique per supplier?**  
    **Client:** Not as a simple database uniqueness rule. Corrected invoices can reuse the number. The system needs to distinguish duplicates from revisions.
16. **Q16. What should happen when the exact same PDF is uploaded again?**  
    **Client:** Link the repeat submission to the original intake/invoice and prevent it from being processed as a second independent invoice.
17. **Q17. What if a matching invoice has already been paid?**  
    **Client:** A confirmed duplicate must be blocked. A paid invoice must not be replaced by a revised invoice without a credit-note or adjustment reconciliation process.
18. **Q18. What if the same invoice number has a different total?**  
    **Client:** Treat it as a possible revised invoice. Show both versions side by side and send them to a supervisor for review.
19. **Q19. How should arithmetic errors be handled?**  
    **Client:** Flag the discrepancy, show the extracted figures and source document, allow a clerk to correct the field, then rerun validation.
20. **Q20. What review roles are required?**  
    **Client:** Accounts Clerk, Supervisor, and Finance Manager. A clerk should not approve their own material correction.
21. **Q21. Which cases require independent approval?**  
    **Client:** Bank changes, high-value invoices, and supplier tax-ID changes should require independent review or dual sign-off according to policy.
22. **Q22. What should the dashboard show?**  
    **Client:** Waiting, passed, needs review, potential duplicates, rejected/returned records, processing failures, average turnaround, and aging.
23. **Q23. What bulk upload size should be supported?**  
    **Client:** Around 50–100 PDFs in a batch. One failed document must not stop the rest.
24. **Q24. What reports are useful?**  
    **Client:** Weekly throughput, SLA aging, exception trends, duplicate results, bank changes, correction/override history, and payment-readiness by supplier, due date, and currency.
25. **Q25. What does success look like for the prototype?**  
    **Client:** A working mixed batch demonstration showing extraction, failure isolation, duplicate/revision routing, human review, and a clean export. Accuracy must be measured honestly.

---

## 2. Engineer / Solution Architect Q&A and Decisions

1. **Q1. Why use both PyMuPDF and OCR?**  
   **Engineer:** Digital PDFs often contain selectable text, so PyMuPDF is a fast first path. Scanned PDFs and images need OCR. Routing by document characteristics avoids running OCR unnecessarily.
2. **Q2. Why use OpenOCR for scanned documents?**  
   **Engineer:** It is the selected OCR candidate for the challenge. Its installation and inference interface must be validated against the repository's actual quickstart before integration; the implementation must not assume an untested API.
3. **Q3. What happens if OCR or the LLM fails?**  
   **Engineer:** The invoice is marked with a processing/extraction failure state, the rest of the batch continues, and the document can be retried. Core deterministic validation and manual correction must work without an LLM.
4. **Q4. What should the LLM do?**  
   **Engineer:** Convert extracted text into a structured candidate representation, interpret ambiguous labels, and optionally summarize exceptions. It must not determine final validity, approve suppliers, authorize bank changes, or make payment decisions.
5. **Q5. How do we prevent arithmetic hallucinations?**  
   **Engineer:** Recalculate line totals, subtotal, tax, and grand total in Python using decimal arithmetic and configured tolerances. Treat extracted values as inputs, not trusted calculations.
6. **Q6. How should exact duplicate uploads be stored?**  
   **Engineer:** Store every upload attempt in an `invoice_intakes` table. Hash the raw file with SHA-256, link a repeat intake to the original intake/invoice, and quarantine it. Do not discard the event.
7. **Q7. Should invoices have a unique constraint on supplier and invoice number?**  
   **Engineer:** No. A flat unique constraint would reject legitimate revisions. Use supplier-clustered candidate lookup and a revision group with explicit links.
8. **Q8. What signals should duplicate detection use?**  
   **Engineer:** Combine document hash, layout/text hash, normalized invoice number, invoice date window, total, currency, and line-item signature. Persist each signal and the match score for explainability.
9. **Q9. Can a similarity score automatically block an invoice?**  
   **Engineer:** No. Scores are evidence for routing. Exact-file repeats can be quarantined; confirmed duplicates of paid/approved/exported invoices can be hard-blocked; fuzzy candidates require human review.
10. **Q10. How should invoice revisions be represented?**  
    **Engineer:** Keep each version as a separate invoice row, share a stable `invoice_group_id`, increment `revision_seq`, and link the newer row to the previous one through `supersedes_invoice_id`.
11. **Q11. When can the previous revision become superseded?**  
    **Engineer:** Only after authorized review and only if the previous version has not been paid. If it is already paid, require credit-note/adjustment reconciliation. Exported records require explicit reconciliation before replacement.
12. **Q12. Why separate `invoice_intakes` from `invoices`?**  
    **Engineer:** Intake records preserve every upload attempt, including duplicates and failed documents. Invoice records represent business invoice versions. The separation supports auditability and avoids losing duplicate submission history.
13. **Q13. How should supplier clustering work?**  
    **Engineer:** Use canonical `supplier_id` when matched, otherwise a normalized stable tax identifier. Fuzzy name/address can produce candidates only. Bank details must not be the sole supplier identity signal and should be protected, for example with keyed hashes.
14. **Q14. How should concurrency be handled?**  
    **Engineer:** Run duplicate checks and invoice creation in a transaction. Lock the relevant candidate/group rows or use appropriate transaction isolation and unique intake-level constraints to prevent two concurrent uploads creating duplicate work.
15. **Q15. What if `document_sha256` is added NOT NULL to an existing table?**  
    **Engineer:** An `ALTER TABLE` adding a `NOT NULL` column without a default can fail when existing rows are present. Add it nullable, backfill hashes, then set `NOT NULL`; alternatively use a fresh schema for an empty development database.
16. **Q16. Why not make `invoices.document_sha256` globally unique?**  
    **Engineer:** A unique constraint can prevent preserving repeated invoice records and their audit context. Prefer a non-unique index on intake hashes and explicit linking/quarantine. Enforce uniqueness only where the chosen lifecycle model truly requires it.
17. **Q17. How should audit logs work?**  
    **Engineer:** Append events rather than overwriting history. Record actor, action, entity, timestamp, before/after values, reason, and correlation/intake ID. Restrict modification of audit records.
18. **Q18. How should CSV export be protected?**  
    **Engineer:** Export only eligible approved records, exclude superseded and unresolved invoices, record who exported and when, and store an export batch/history record. Export is not proof of ERP acceptance or payment.
19. **Q19. How should free-tier LLM limits affect the architecture?**  
    **Engineer:** The provider is configurable and optional. Add timeouts, bounded retries, graceful degradation, and a manual-review path. Never make core workflow dependent on a paid model quota.
20. **Q20. What is the smallest useful MVP?**  
    **Engineer:** Upload, extraction, deterministic validation, supplier checks, duplicate/revision routing, human correction/review, audit trail, and CSV export. Avoid ERP integration, payment execution, custom model training, and complex workflow configuration.

---

## 3. What was built, and questions still open

### How the answers above compare with what was built

The answers describe the full product. This version covers part of it.

| Topic | In this version |
|---|---|
| Digital PDFs, scans, PNG and JPEG images | Built |
| Duplicates, revisions, supplier and bank checks | Built |
| Correction, independent review, audit log | Built, but without login, so identities are not verified |
| Language model as a second reader | Optional, off by default, not tested with a real model |
| Two approvers for high-value invoices | Not built |
| Bulk upload, CSV export, reports, aging | Not built |

### Assumptions

- Amounts may differ by up to 0.01 because of rounding.
- Same supplier, number and total means the same bill. Same supplier and number with a different total means a revision.
- A bill that matches one already approved is blocked. Any other likely match needs a person to decide.
- An invoice from an unknown supplier needs review. It never creates a supplier.
- A currency is recorded only if the invoice states it. A plain `$` is not enough.
- An OCR confidence below 95% means the scan needs a closer look. This limit comes from very few test images and should be tuned on real ones.

### Questions for a real council

1. How exactly did the double payment happen: same file, new scan, or different number?
2. Can we have about 50 anonymised invoices from your most common suppliers?
3. Which file format does the finance system import?
4. Above what amount are two approvers required?
5. How long must uploaded files and rejected copies be kept?
6. Which sign-in system do staff use?
7. What rounding difference is acceptable?
