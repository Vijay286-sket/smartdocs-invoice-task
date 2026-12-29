# Demo script (about 4 minutes)

**Before recording**

- Open the live app once and wait until it responds.
- Use invoices that are not in the list yet. If `BW/2291` is already there from an earlier run, use a fresh local database.
- Have the files in `demo_invoices/messy/` ready.

| Time | Do | Say |
|---|---|---|
| 0:00 | Show the Overview page | "A council paid the same invoice twice last month. This tool reads invoices and tells the clerk which are safe to approve and which need a closer look." |
| 0:25 | Upload `m1_trade_layout.pdf` and open it | "The original is on the left and what the tool read is on the right. All checks passed, but a person still decides." |
| 1:00 | Approve it as `supervisor@council.local` | "Now this bill is approved." |
| 1:15 | Upload `m2_phone_photo_of_m1.jpg` | "Here is the same bill again, as a photo. It is a different file, so comparing files would miss it. The tool reads the photo, recognises the bill and blocks it. This is the double payment we wanted to stop." |
| 1:55 | Upload `m3_revised_total.pdf` | "Same number, different total. This is a corrected invoice, so the clerk compares both versions." |
| 2:20 | Upload `m4_changed_bank.pdf` | "The bank account differs from our approved record. The clerk must check using contact details already on file." |
| 2:45 | Upload `05_synthetic_correction_candidate.pdf`, correct the total to 110.00 and save | "The total did not add up. I correct it, and the checks run again. I cannot approve my own correction." |
| 3:20 | Upload `m9_very_poor_photo.jpg` | "Here the tool gets it wrong. It misread the invoice number. But it marks the invoice as invalid, so nobody approves it by accident." |
| 3:45 | Show the known limits in the README | "There is no login yet, only English labels work, and I tested with made-up invoices. Next I would add sign-in and measure accuracy on real ones." |
