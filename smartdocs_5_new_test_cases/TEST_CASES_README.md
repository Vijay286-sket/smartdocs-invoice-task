# SmartDocs – 5 New Synthetic Invoice Test Cases

All suppliers, addresses, bank references and invoice data in these files are fictional.
Use these files only for testing; do not treat them as real invoices.

| File | Scenario | Expected result / what to inspect |
|---|---|---|
| TC01_clean_valid_invoice.pdf | Clean, arithmetically consistent invoice | Should extract key fields and normally reach Passed if supplier/master-data checks allow it. Human approval is still required. |
| TC02_total_mismatch.pdf | Grand total is intentionally incorrect | Should be Invalid or Needs Review according to your configured arithmetic rule; must not be silently approved. Expected total from subtotal + GST is INR 9,558.00, while the printed total is INR 10,158.00. |
| TC03_missing_invoice_number.pdf | Required invoice number unavailable | Should be Invalid / approval-blocked if invoice number is mandatory. |
| TC04_duplicate_of_TC01.pdf | Same supplier, invoice number, date and total as TC01, but a different layout | Upload after TC01. Should be detected as a possible duplicate; if TC01 has already been approved, approval should be blocked according to the duplicate rule. |
| TC05_low_quality_scan.pdf | Faint, slightly rotated and blurred scan-style PDF | Inspect OCR confidence and extracted line items. Weak or uncertain extraction should go to Needs Review, not be guessed or silently approved. |

## Suggested test order
1. Upload TC01 and record the extracted values and status.
2. Upload TC02 and check the subtotal/tax/total validation.
3. Upload TC03 and check required-field validation.
4. Approve TC01 only if your workflow permits it, then upload TC04 and test duplicate handling.
5. Upload TC05 and record OCR omissions or incorrect values.

Record the actual result in `docs/VERIFICATION_LOG.md`. The expected outcomes above are test hypotheses, not claims that the deployed app has already passed them.
