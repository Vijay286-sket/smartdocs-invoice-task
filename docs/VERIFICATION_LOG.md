# Verification log

All invoices are **synthetic**. They were made for this project, and the correct values are known because we wrote them. They do not show how accurate the tool is on real invoices.

**Setup:** the real backend on a local PostgreSQL 17 database with the two demo suppliers, December 2026. Each file was uploaded through the API and the result was compared with the document. The language-model reader was off.

## Results by invoice

Files marked "messy" are in `demo_invoices/messy/`. The rest are in `demo_invoices/`.

| # | File | What it tests | Result | Read correctly? |
|---|---|---|---|---|
| 1 | `01_synthetic_valid_invoice.pdf` | Clean invoice, unknown supplier | Needs review: new supplier | Yes |
| 2 | `02_synthetic_total_mismatch.pdf` | 300 + 30 printed as 999 | Invalid: totals do not match. Approval refused | Yes |
| 3 | `03_synthetic_missing_fields.pdf` | No number or amounts | Invalid: missing fields left empty | Yes |
| 4 | `04_synthetic_scanned_empty.pdf` | Blank scan | Processing failed, with a clear message | Yes, nothing invented |
| 5 | `05_synthetic_correction_candidate.pdf` | Wrong total, then corrected | Invalid. After correction: needs review. The corrector could not approve it, a supervisor could | Yes. The document has no line items |
| 6 | `06_synthetic_scanned_readable_invoice.pdf` | Readable scan | Needs review: new supplier | Yes |
| 7 | `smartdocs_success_case_digital_invoice.pdf` | Clean invoice, approved supplier | **Passed** | Yes, 3 line items |
| 8 | `smartdocs_success_case_scanned_invoice.pdf` | Scan of no. 7 | Needs review: possible duplicate | Yes, 3 line items |
| 9 | `m1_trade_layout.pdf` (messy) | Everyday trade layout | **Passed** | Yes |
| 10 | `m2_phone_photo_of_m1.jpg` (messy) | Photo of no. 9 | Needs review: possible duplicate. **Blocked** if no. 9 is already approved | **Partly:** line items not read |
| 11 | `m3_revised_total.pdf` (messy) | Same number, new total | Needs review: version 2 | Yes |
| 12 | `m4_changed_bank.pdf` (messy) | New bank account | Needs review: bank details changed | Yes |
| 13 | `m5_credit_note.pdf` (messy) | Credit note | Needs review: −165.00 | Yes |
| 14 | `m6_freight_outside_table.pdf` (messy) | Freight below the table | Invalid: lines do not add up | **Partly:** freight line missed |
| 15 | `m7_two_pages.pdf` (messy) | 15 lines on 2 pages | **Passed** | Yes |
| 16 | `m8_german.pdf` (messy) | German labels | Invalid: missing fields | **No:** only supplier and currency |
| 17 | `m9_very_poor_photo.jpg` (messy) | Blurred, dark photo | Invalid: missing fields, weak scan | **No:** see below |

Uploading exactly the same file a second time was also tested, with nos. 7 and 9. It is held as a duplicate and no second invoice is created.

## What the tool got wrong

| File | Mistake | Did the clerk get a warning? |
|---|---|---|
| `m9_very_poor_photo.jpg` | Number read as **BW/2020**, really BW/2320. Tax read as **105.00**, really 15.00. Date, totals and lines not read | Yes: invalid, and marked as a weak scan |
| `m8_german.pdf` | Number, date and amounts not found | Yes: invalid, fields empty |
| `m2_phone_photo_of_m1.jpg` | Line items not read | Yes: needs review |
| `m6_freight_outside_table.pdf` | 35.00 freight charge missed as a line | Yes: invalid. The clerk adds the line |
| `m3_revised_total.pdf` | When two copies of the earlier bill exist, the same warning is shown twice | Harmless repetition |

No wrong value got the result "passed" in this set. That is encouraging, but 17 made-up files cannot prove it for real invoices. A wrong value that still adds up, such as a misread number on a clear scan, could pass. This is why the original is shown beside the fields and a person always approves.

## What the first version got wrong

Testing the first version found these problems. All are fixed, and the main ones have automated tests.

- The same bill sent as a different file passed, and **both copies could be approved**.
- An invalid invoice could be approved.
- An approved invoice could still be edited, for example from 1,180 to 90,000.
- A missing date became today's date, and missing amounts became 0.
- Some findings disappeared when the invoice was opened again.
- Changed bank details were not noticed.
- On a common layout, the amount before tax was read as the total.
- Photos were rejected.

Mistakes made while fixing it were caught in the same way:

- The new reader first lost the number and line items on scan no. 8.
- It also invented an extra line item on one file.
- The limit for "weak scan" was first set at 0.90 confidence. File no. 17 scored 0.919 and was not marked, so the limit is now 0.95.

## How it was checked

| Check | Result |
|---|---|
| Automated tests, including real OCR | 34 passed |
| Approve no. 9, then upload its photo and try to approve that | Refused: "Paying this would pay the bill twice" |
| Upload 4 copies and approve all 4 at the same moment | 1 approved, 3 refused |
| Apply, undo and reapply the database change | Worked |
| Upgrade a database filled by the first version | Worked. Old "passed" invoices were marked for a new review |
| Correct and approve an invoice in Chrome | Worked. An invalid invoice offers no approval option |
| Frontend build | Passed |

**Not checked:** real supplier invoices, the optional reader with a real language model, large numbers of users, and accessibility.
