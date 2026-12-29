import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ShieldAlert,
  Wrench,
  XCircle,
} from "lucide-react";
import { formatAmount, formatMoney } from "../format";
import type {
  InvoiceDetail,
  InvoiceIntake,
  VerificationReason,
  VerificationStatus,
} from "../types";
import {
  IntakeStatusBadge,
  LifecycleBadge,
  VerificationBadge,
} from "./StatusBadge";

const REASON_TITLES: Record<string, string> = {
  ALL_CHECKS_PASSED: "All Deterministic Checks Passed",
  ERR_DUP_SUBMISSION: "Exact File Duplicate Detected",
  ERR_DUP_PAID: "Duplicate of an Approved or Paid Invoice",
  ERR_TOTAL_MISMATCH: "Financial Arithmetic Mismatch",
  ERR_BLOCKED_SUPPLIER: "Blocked or Inactive Supplier",
  ERR_CORRUPT_FILE: "Corrupt or Unreadable PDF",
  SCANNED_OR_EMPTY_PDF: "Scanned or Image-Only PDF (No Extractable Text)",
  REV_NEW_SUPPLIER: "Unregistered Supplier",
  REV_MISSING_FIELD: "Missing Field",
  REV_POTENTIAL_DUPLICATE: "Possible Duplicate Invoice",
  REV_REVISED_INV: "Different Version of an Existing Invoice",
  REV_BANK_CHANGE: "Check the Bank Details",
  REV_SUPPLIER_MISMATCH: "Supplier Details Do Not Match",
  REV_SUPPLIER_PENDING: "Supplier Not Yet Approved",
  REV_CREDIT_NOTE: "Credit Note",
  REV_OCR_LOW: "Hard-to-Read Document",
  REV_AI_FILLED: "Value Read by AI",
  REV_AI_DISAGREES: "AI and Rules Disagree",
  REV_LEGACY_RECORD: "Checked by an Earlier Version",
};

function getReadableTitle(code: string): string {
  return REASON_TITLES[code] ?? code.replace(/_/g, " ");
}

function formatDisplayField(value: string | null | undefined): string {
  if (!value) {
    return "Not extracted";
  }
  return value;
}

function parseMoney(raw: string | null | undefined): number | null {
  if (!raw) return null;
  const n = Number(raw);
  return Number.isFinite(n) ? n : null;
}

interface VerificationOutcomeCardProps {
  verificationStatus: VerificationStatus;
  reasons: VerificationReason[];
  invoice?: InvoiceDetail | null;
  intake?: InvoiceIntake | null;
  isDuplicate?: boolean;
  onGoToCorrection?: () => void;
  onGoToReview?: () => void;
}

export function VerificationOutcomeCard({
  verificationStatus,
  reasons,
  invoice,
  intake,
  isDuplicate = false,
  onGoToCorrection,
  onGoToReview,
}: VerificationOutcomeCardProps) {
  const duplicateDetected =
    isDuplicate ||
    intake?.intake_status === "duplicate_quarantined" ||
    reasons.some((r) => r.code === "ERR_DUP_SUBMISSION");

  const hasArithmeticMismatch = reasons.some(
    (r) => r.code === "ERR_TOTAL_MISMATCH"
  );

  const subNum = parseMoney(invoice?.subtotal);
  const taxNum = parseMoney(invoice?.tax_amount);
  const computedSum =
    subNum !== null && taxNum !== null ? (subNum + taxNum).toFixed(2) : null;

  // 4. EXACT DUPLICATE STATE
  if (duplicateDetected) {
    return (
      <div className="outcome-panel outcome-duplicate">
        <div className="outcome-header">
          <div className="outcome-icon-wrap duplicate">
            <ShieldAlert size={22} />
          </div>
          <div style={{ flex: 1 }}>
            <div className="outcome-eyebrow">Duplicate Prevention</div>
            <h3 className="outcome-title">
              Potential Duplicate Payment Prevented
            </h3>
            <p className="outcome-desc">
              This document&apos;s SHA-256 hash matches a previously submitted
              invoice. The duplicate intake attempt has been retained for audit
              traceability and quarantined so no second payable invoice is
              created.
            </p>
          </div>
          <div className="outcome-badges">
            {intake && <IntakeStatusBadge status={intake.intake_status} />}
            <VerificationBadge status="invalid" />
          </div>
        </div>

        <div className="outcome-meta-grid">
          <div>
            <div className="summary-label">Uploaded Filename</div>
            <div className="summary-val">
              {intake?.original_filename ?? "Repeated submission"}
            </div>
          </div>
          <div>
            <div className="summary-label">Matched SHA-256</div>
            <div className="summary-val mono">
              {(intake?.document_sha256 ?? invoice?.document_sha256 ?? "").slice(
                0,
                20
              )}
              …
            </div>
          </div>
          <div>
            <div className="summary-label">Original Invoice</div>
            <div className="summary-val">
              {invoice
                ? `${formatDisplayField(invoice.invoice_number)} (${formatMoney(invoice.currency, invoice.total_amount)})`
                : "Linked to original intake"}
            </div>
          </div>
        </div>

        <div className="outcome-audit-foot">
          Audit Reason Code: <span className="mono">ERR_DUP_SUBMISSION</span>
        </div>
      </div>
    );
  }

  // 1. PASSED STATE
  if (verificationStatus === "passed") {
    return (
      <div className="outcome-panel outcome-passed">
        <div className="outcome-header">
          <div className="outcome-icon-wrap passed">
            <CheckCircle2 size={22} />
          </div>
          <div style={{ flex: 1 }}>
            <div className="outcome-eyebrow">Verification Passed</div>
            <h3 className="outcome-title">All verification checks passed.</h3>
            <p className="outcome-desc">
              This invoice is ready for authorized human approval. Passing
              automated checks does not automatically approve or pay the
              invoice.
            </p>
          </div>
          <div className="outcome-badges">
            {intake && <IntakeStatusBadge status={intake.intake_status} />}
            <VerificationBadge status="passed" />
            {invoice && <LifecycleBadge status={invoice.lifecycle_status} />}
          </div>
        </div>

        {invoice && (
          <div className="outcome-meta-grid">
            <div>
              <div className="summary-label">Invoice Number</div>
              <div className="summary-val">
                {formatDisplayField(invoice.invoice_number)}
              </div>
            </div>
            <div>
              <div className="summary-label">Supplier</div>
              <div className="summary-val">
                {formatDisplayField(invoice.supplier_name)}
              </div>
            </div>
            <div>
              <div className="summary-label">Invoice Date</div>
              <div className="summary-val">{formatDisplayField(invoice.invoice_date)}</div>
            </div>
            <div>
              <div className="summary-label">Amount</div>
              <div className="summary-val mono">
                {formatMoney(invoice.currency, invoice.total_amount)}
              </div>
            </div>
          </div>
        )}

        <div className="checks-list">
          <div className="checks-heading">Validation Checks Completed</div>
          <div className="check-row passed">
            <CheckCircle2 size={15} />
            <span>Mandatory invoice fields present</span>
          </div>
          <div className="check-row passed">
            <CheckCircle2 size={15} />
            <span>Decimal subtotal, tax, and total arithmetic reconciled</span>
          </div>
          <div className="check-row passed">
            <CheckCircle2 size={15} />
            <span>Supplier verified as active in supplier master</span>
          </div>
          <div className="check-row passed">
            <CheckCircle2 size={15} />
            <span>No matching or earlier version of this invoice found</span>
          </div>
        </div>

        <div className="outcome-actions-bar">
          <span className="outcome-audit-foot">
            Audit Code:{" "}
            <span className="mono">
              {reasons[0]?.code ?? "ALL_CHECKS_PASSED"}
            </span>
          </span>
          {onGoToReview && (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={onGoToReview}
            >
              Proceed to Human Approval <ArrowRight size={14} />
            </button>
          )}
        </div>
      </div>
    );
  }

  // 2. NEEDS REVIEW STATE
  if (verificationStatus === "needs_review") {
    return (
      <div className="outcome-panel outcome-review">
        <div className="outcome-header">
          <div className="outcome-icon-wrap review">
            <AlertTriangle size={22} />
          </div>
          <div style={{ flex: 1 }}>
            <div className="outcome-eyebrow">Exception Routing</div>
            <h3 className="outcome-title">Human attention required.</h3>
            <p className="outcome-desc">
              Extraction completed, but unresolved warnings prevent automatic
              verification pass. Review the unresolved issues below before
              recording an approval decision.
            </p>
          </div>
          <div className="outcome-badges">
            {intake && <IntakeStatusBadge status={intake.intake_status} />}
            <VerificationBadge status="needs_review" />
            {invoice && <LifecycleBadge status={invoice.lifecycle_status} />}
          </div>
        </div>

        <div className="findings-stack">
          {reasons.map((r, idx) => (
            <div key={`${r.code}-${idx}`} className="finding-item warning">
              <AlertTriangle
                size={16}
                style={{ flexShrink: 0, marginTop: 2 }}
              />
              <div>
                <div style={{ fontWeight: 600 }}>
                  {getReadableTitle(r.code)}
                </div>
                <div style={{ fontSize: "0.84rem" }}>{r.message}</div>
                <div className="outcome-audit-foot" style={{ marginTop: 2 }}>
                  Reason Code: <span className="mono">{r.code}</span>
                </div>
              </div>
            </div>
          ))}
        </div>

        <div className="recommended-box">
          <strong>Next step:</strong> Compare the points above with the
          document. Correct the fields, or approve with a comment that says how
          each point was resolved.
        </div>

        {onGoToReview && (
          <div className="outcome-actions-bar">
            <span />
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={onGoToReview}
            >
              Open Human Review <ArrowRight size={14} />
            </button>
          </div>
        )}
      </div>
    );
  }

  // 3. INVALID STATE
  return (
    <div className="outcome-panel outcome-invalid">
      <div className="outcome-header">
        <div className="outcome-icon-wrap invalid">
          <XCircle size={22} />
        </div>
        <div style={{ flex: 1 }}>
          <div className="outcome-eyebrow">Validation Blocked</div>
          <h3 className="outcome-title">Verification checks failed.</h3>
          <p className="outcome-desc">
            This invoice has blocking validation or extraction errors and{" "}
            <strong>must not be approved or exported</strong> until resolved.
          </p>
        </div>
        <div className="outcome-badges">
          {intake && <IntakeStatusBadge status={intake.intake_status} />}
          <VerificationBadge status="invalid" />
          {invoice && <LifecycleBadge status={invoice.lifecycle_status} />}
        </div>
      </div>

      {hasArithmeticMismatch && invoice && (
        <div className="mismatch-compare">
          <div>
            <div className="summary-label">Subtotal + Tax (Computed)</div>
            <div className="summary-val mono">
              {formatAmount(invoice.subtotal)} + {formatAmount(invoice.tax_amount)} ={" "}
              {computedSum ?? "N/A"}
            </div>
          </div>
          <div>
            <div className="summary-label">Extracted Total</div>
            <div className="summary-val mono" style={{ color: "var(--danger-text)" }}>
              {formatMoney(invoice.currency, invoice.total_amount)}
            </div>
          </div>
        </div>
      )}

      <div className="findings-stack">
        {reasons.map((r, idx) => (
          <div key={`${r.code}-${idx}`} className={`finding-item ${r.severity}`}>
            <XCircle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
            <div>
              <div style={{ fontWeight: 600 }}>{getReadableTitle(r.code)}</div>
              <div style={{ fontSize: "0.84rem" }}>{r.message}</div>
              <div className="outcome-audit-foot" style={{ marginTop: 2 }}>
                Reason Code: <span className="mono">{r.code}</span>
              </div>
            </div>
          </div>
        ))}
      </div>

      {onGoToCorrection && invoice && (
        <div className="outcome-actions-bar">
          <span className="outcome-audit-foot">
            Correct extracted values and re-run deterministic verification.
          </span>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={onGoToCorrection}
          >
            <Wrench size={14} /> Correct Extracted Fields
          </button>
        </div>
      )}
    </div>
  );
}
