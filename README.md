# The Invoice That Almost Got Paid: Vijay

- **Live app:** https://smartdocs-invoice-task-phi.vercel.app (free hosting: the first request after a quiet period can take about 30 seconds or more)
- **API docs:** https://smartdocs-api-rxa1.onrender.com/docs
- **More detail:** [verification log](docs/VERIFICATION_LOG.md) · [questions and assumptions](docs/QUESTIONS_AND_ASSUMPTIONS.md) · [demo script](docs/DEMO_SCRIPT.md)

## The problem, in my words

A council accounts clerk types invoices into a payment system by hand. Last month one bill was paid twice. The second copy probably did not look like a copy: it could have been a scan, a photo or a re-send of the same bill.

So reading the invoice is only half of the job. The tool also has to tell the clerk **which invoices are safe to approve and which need a person to look**, and it must say so when it could not read something. A confident wrong number is worse than an empty box.

## Questions I asked (and the answers), and questions I'd still ask

I had no access to a real council. The 25 "client" answers in [the questions document](docs/QUESTIONS_AND_ASSUMPTIONS.md) are **simulated** and are used as assumptions, not facts. The ones that shaped the design most:

| Question | Assumed answer | What it changed |
|---|---|---|
| Can the same bill arrive as a different file? | Yes, as another scan or layout | Duplicates are found by content, not only by file |
| Can an invoice number be reused? | Yes, for a corrected invoice | Same number with a new total is a revision, not a duplicate |
| What if bank details change? | Stop and verify independently | Bank details are compared with the approved supplier record |
| Can a clerk approve their own correction? | No | Anyone who corrected an invoice cannot approve it |

I would still ask:

1. How exactly did last month's double payment happen? Was it the same file, a scan, or a new number?
2. Which layouts and languages do your most common suppliers use, and can I have 50 anonymised examples?
3. Which file format does the payment system import?
4. Who may approve, and above what amount do you need two people?

## Assumptions I made

- The tool never pays anything. It prepares a checked record for a person to approve.
- Someone maintains the list of approved suppliers. An invoice never creates or changes a supplier.
- Amounts may differ by 0.01 because of rounding.
- A missing due date or purchase order number is not an error.
- If an invoice shows only `$`, the currency stays empty, because the tool cannot know which dollar it is.

## What I built and how to run it

Upload a PDF, PNG or JPEG. The tool reads the supplier, number, dates, line items and totals, then shows them **next to the original document** with one of three results:

| Result | Meaning |
|---|---|
| **Passed** | Every check passed. A person still approves it. |
| **Needs review** | Something needs a decision, such as a possible duplicate, a new supplier, changed bank details, a credit note or a weak scan. Approval requires a comment. |
| **Invalid** | A required value is missing, the sums do not add up, or the bill is already approved. Approval is blocked until it is fixed. |

### How it reads an invoice

1. If the PDF contains text, that text is used directly (PyMuPDF and pdfplumber).
2. Scans and photos go through **OpenOCR, an AI text-recognition model** that runs on the server. This is the AI in the default setup.
3. Rules written in Python find the fields. Values that are not found stay empty.
4. Optionally, a language model reads the text a second time. It can only fill an empty field with a value that is present in the document, and it reports disagreements instead of overwriting. It is **off by default** and has been tested only with simulated responses, not with a real model.

Whether an invoice may be approved is always decided by fixed rules and a person, never by AI.

### Design choices

- **Duplicates:** the tool compares supplier, number, total and currency, date and line items. The check runs again at the moment of approval, and approvals are handled one at a time, so two people cannot approve two copies at once.
- **Revisions:** same supplier and number with a different total becomes a new version. The earlier version is retired only when the new one is approved.
- **Bank details:** only a keyed hash is stored in the supplier record and the invoice fields. The original file, which may show the details, is stored so that the clerk can compare it.
- **Approved invoices are locked.** They must be returned before anyone can edit them.
- **Original files are stored in PostgreSQL**, because the free host deletes local files on restart. For real volumes I would use object storage.

### Run it locally

You need Python 3.12, Node 20 or newer, and an empty PostgreSQL database.

```powershell
# 1. Settings: copy the example, then set DATABASE_URL in .env
copy .env.example .env

# 2. Backend
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
python -m app.seed          # adds two made-up suppliers for the demo
uvicorn app.main:app --reload

# 3. Frontend, in a second terminal
cd frontend
npm install
npm run dev                 # http://localhost:5173
```

The first scan downloads the OCR model, so it is slower. With `ENVIRONMENT=production`, the backend applies migrations and adds the demo suppliers by itself when it starts.

To run the tests, point `DATABASE_URL` at a **test database** and run `python -m pytest` in `backend/`. Each test is rolled back.

### Known limits

- **There is no login.** The clerk and supervisor email addresses are typed in, so the "cannot approve your own correction" rule can be bypassed by typing another address. Real sign-in is needed before real use.
- **English labels only.** A German test invoice was marked invalid with most fields empty.
- **Photos are weaker than PDFs.** On one readable photo the header was right but the line items were not read. On a very poor photo the invoice number was wrong. Both were flagged.
- **Charges printed outside the table**, such as freight, are not added as line items. The sums then do not match and the clerk adds the line.
- **OCR on the live app has not been tested.** Scans and photos were tested locally. The free host has little memory and CPU, so they may be slow or fail there.
- **Not built:** bulk upload, CSV export, reports and email intake. An export table exists in the database but nothing uses it.
- `BANK_FINGERPRINT_KEY` has a demo default. Set your own before storing real suppliers.

## How I checked it works

- **34 automated tests** pass against PostgreSQL, including real OCR runs.
- **17 test invoices** went through the running app, including phone-style photos, a revised invoice, changed bank details, a credit note, a two-page invoice and a German invoice.
- **The double-payment case:** an invoice was approved, then a photo of the same bill was uploaded. The tool blocked it: *"Paying this would pay the bill twice."*
- **Two people at once:** four copies approved at the same moment gave one approval and three refusals.

The [verification log](docs/VERIFICATION_LOG.md) lists every file, the result, and **what the tool got wrong**. All test invoices are made up. I have not measured accuracy on real ones.

## How I used AI tools

- **In the product:** OpenOCR reads scans and photos. The optional language model is described above.
- **While building:** Claude Code reviewed the first version, then wrote most of the fixes, tests, test invoices and documentation in the final round.
- **What the review found in the first version:** the same bill sent as a different file passed and could be approved twice, an invalid invoice could be approved, and a missing date was filled with today's date. These are fixed and covered by tests.
- **Where the AI's own work was wrong:** its first rewrite of the reader lost the number and line items on a scan that worked before, and its OCR confidence limit was too low to flag a badly read photo. Running real files through the app exposed both.

## What I'd do next with more time

1. Add sign-in with clerk, supervisor and finance manager roles.
2. Measure accuracy on real, anonymised invoices, then test the second reader with a real model.
3. Add bulk upload and a CSV export of approved invoices.
4. Read line items better from photos, and support more languages.

## Demo

Try the [live app](https://smartdocs-invoice-task-phi.vercel.app) with the files in [`demo_invoices/`](demo_invoices). The [demo script](docs/DEMO_SCRIPT.md) is a four-minute walkthrough.
