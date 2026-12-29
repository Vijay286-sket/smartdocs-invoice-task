import { useEffect, useState, type FormEvent } from "react";
import { ArrowLeft, CheckCircle2, Loader2 } from "lucide-react";
import type { InvoiceDetail, ReviewDecision } from "../types";
import { LifecycleBadge, VerificationBadge } from "./StatusBadge";
import { VerificationOutcomeCard } from "./VerificationOutcomeCard";

type DetailTab = "findings" | "line_items" | "correct" | "review";

interface InvoiceDetailPanelProps {
  invoice: InvoiceDetail;
  busy: boolean;
  onBack?: () => void;
  onSaveCorrection: (payload: {
    invoice_number?: string;
    currency?: string;
    subtotal?: string;
    tax_amount?: string;
    total_amount?: string;
    actor_email: string;
    reason: string;
  }) => Promise<void>;
  onSubmitReview: (payload: {
    reviewer_email: string;
    reviewer_name: string;
    decision: ReviewDecision;
    comments?: string;
  }) => Promise<void>;
}

export function InvoiceDetailPanel({
  invoice,
  busy,
  onBack,
  onSaveCorrection,
  onSubmitReview,
}: InvoiceDetailPanelProps) {
  const [activeTab, setActiveTab] = useState<DetailTab>("findings");

  // Correction form state
  const [editInvNum, setEditInvNum] = useState(invoice.invoice_number);
  const [editCurrency, setEditCurrency] = useState(invoice.currency);
  const [editSubtotal, setEditSubtotal] = useState(invoice.subtotal);
  const [editTax, setEditTax] = useState(invoice.tax_amount);
  const [editTotal, setEditTotal] = useState(invoice.total_amount);
  const [actorEmail, setActorEmail] = useState("clerk@council.local");
  const [correctionReason, setCorrectionReason] = useState(
    "Manual field correction during review"
  );

  // Review form state
  const [reviewerEmail, setReviewerEmail] = useState("supervisor@council.local");
  const [reviewerName, setReviewerName] = useState("Finance Supervisor");
  const [decision, setDecision] = useState<ReviewDecision>("approved");
  const [comments, setComments] = useState("");

  useEffect(() => {
    setEditInvNum(invoice.invoice_number);
    setEditCurrency(invoice.currency);
    setEditSubtotal(invoice.subtotal);
    setEditTax(invoice.tax_amount);
    setEditTotal(invoice.total_amount);
  }, [invoice]);

  async function handleCorrectionSubmit(e: FormEvent) {
    e.preventDefault();
    await onSaveCorrection({
      invoice_number: editInvNum,
      currency: editCurrency,
      subtotal: editSubtotal,
      tax_amount: editTax,
      total_amount: editTotal,
      actor_email: actorEmail,
      reason: correctionReason,
    });
  }

  async function handleReviewSubmit(e: FormEvent) {
    e.preventDefault();
    await onSubmitReview({
      reviewer_email: reviewerEmail,
      reviewer_name: reviewerName,
      decision,
      comments: comments.trim() || undefined,
    });
    setComments("");
  }

  return (
    <section className="surface-card">
      <div className="card-header">
        <div style={{ display: "flex", alignItems: "center", gap: "0.65rem" }}>
          {onBack && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={onBack}
            >
              <ArrowLeft size={14} /> Back
            </button>
          )}
          <div>
            <h2 className="card-title">Invoice {invoice.invoice_number}</h2>
            <p className="card-subtitle">
              {invoice.supplier_name ?? "Unmatched Supplier"} · SHA-256{" "}
              <span className="mono">{invoice.document_sha256.slice(0, 12)}…</span>
            </p>
          </div>
        </div>
        <div style={{ display: "flex", gap: "0.45rem", flexWrap: "wrap" }}>
          <VerificationBadge status={invoice.verification_status} />
          <LifecycleBadge status={invoice.lifecycle_status} />
        </div>
      </div>

      {/* A. Invoice Summary */}
      <div className="summary-grid">
        <div>
          <div className="summary-label">Invoice Date</div>
          <div className="summary-val">{invoice.invoice_date}</div>
        </div>
        <div>
          <div className="summary-label">Subtotal / Tax</div>
          <div className="summary-val mono">
            {invoice.subtotal} + {invoice.tax_amount}
          </div>
        </div>
        <div>
          <div className="summary-label">Total Amount</div>
          <div className="summary-val mono">
            {invoice.currency} {invoice.total_amount}
          </div>
        </div>
      </div>

      {/* Tabs */}
      <div className="tabs-bar" role="tablist">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "findings"}
          className={`tab-btn ${activeTab === "findings" ? "active" : ""}`}
          onClick={() => setActiveTab("findings")}
        >
          Findings ({invoice.verification_reasons.length})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "line_items"}
          className={`tab-btn ${activeTab === "line_items" ? "active" : ""}`}
          onClick={() => setActiveTab("line_items")}
        >
          Line Items ({invoice.line_items.length})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "correct"}
          className={`tab-btn ${activeTab === "correct" ? "active" : ""}`}
          onClick={() => setActiveTab("correct")}
        >
          Correct Fields
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "review"}
          className={`tab-btn ${activeTab === "review" ? "active" : ""}`}
          onClick={() => setActiveTab("review")}
        >
          Human Review &amp; History ({invoice.reviews.length})
        </button>
      </div>

      {/* B. Verification Findings */}
      {activeTab === "findings" && (
        <VerificationOutcomeCard
          verificationStatus={invoice.verification_status}
          reasons={invoice.verification_reasons}
          invoice={invoice}
          onGoToCorrection={() => setActiveTab("correct")}
          onGoToReview={() => setActiveTab("review")}
        />
      )}

      {/* C. Extracted Line Items */}
      {activeTab === "line_items" && (
        <div>
          {invoice.line_items.length === 0 ? (
            <div className="empty-state">
              No structured line items were extracted from this PDF.
            </div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Description</th>
                    <th>Qty</th>
                    <th>Unit Price</th>
                    <th>Tax</th>
                    <th>Line Total</th>
                  </tr>
                </thead>
                <tbody>
                  {invoice.line_items.map((li) => (
                    <tr key={li.id} style={{ cursor: "default" }}>
                      <td>{li.description}</td>
                      <td className="mono">{li.quantity}</td>
                      <td className="mono">{li.unit_price}</td>
                      <td className="mono">{li.tax_amount}</td>
                      <td className="mono">
                        <strong>{li.line_total}</strong>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* D. Correct Extracted Fields */}
      {activeTab === "correct" && (
        <form onSubmit={handleCorrectionSubmit} className="form-grid">
          <label className="field-label">
            Invoice Number
            <input
              className="field-input"
              value={editInvNum}
              onChange={(e) => setEditInvNum(e.target.value)}
              required
            />
          </label>
          <label className="field-label">
            Currency (ISO-4217)
            <input
              className="field-input"
              value={editCurrency}
              onChange={(e) => setEditCurrency(e.target.value.toUpperCase())}
              maxLength={3}
              required
            />
          </label>

          <div className="form-group-3">
            <label className="field-label">
              Subtotal
              <input
                className="field-input mono"
                value={editSubtotal}
                onChange={(e) => setEditSubtotal(e.target.value)}
                required
              />
            </label>
            <label className="field-label">
              Tax Amount
              <input
                className="field-input mono"
                value={editTax}
                onChange={(e) => setEditTax(e.target.value)}
                required
              />
            </label>
            <label className="field-label">
              Total Amount
              <input
                className="field-input mono"
                value={editTotal}
                onChange={(e) => setEditTotal(e.target.value)}
                required
              />
            </label>
          </div>

          <label className="field-label">
            Clerk Email
            <input
              className="field-input"
              type="email"
              value={actorEmail}
              onChange={(e) => setActorEmail(e.target.value)}
              required
            />
          </label>
          <label className="field-label">
            Correction Reason
            <input
              className="field-input"
              value={correctionReason}
              onChange={(e) => setCorrectionReason(e.target.value)}
              required
            />
          </label>

          <div className="field-label full" style={{ marginTop: "0.25rem" }}>
            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? (
                <>
                  <Loader2 size={15} /> Saving &amp; Re-Verifying...
                </>
              ) : (
                "Save Correction & Re-Verify"
              )}
            </button>
          </div>
        </form>
      )}

      {/* E. Human Review & F. Review History */}
      {activeTab === "review" && (
        <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
          <form onSubmit={handleReviewSubmit} className="form-grid">
            <label className="field-label">
              Reviewer Email
              <input
                className="field-input"
                type="email"
                value={reviewerEmail}
                onChange={(e) => setReviewerEmail(e.target.value)}
                required
              />
            </label>
            <label className="field-label">
              Reviewer Name
              <input
                className="field-input"
                value={reviewerName}
                onChange={(e) => setReviewerName(e.target.value)}
                required
              />
            </label>
            <label className="field-label full">
              Decision
              <select
                className="field-input"
                value={decision}
                onChange={(e) => setDecision(e.target.value as ReviewDecision)}
              >
                <option value="approved">Approved</option>
                <option value="returned_for_correction">
                  Returned for Correction
                </option>
                <option value="rejected">Rejected</option>
              </select>
            </label>
            <label className="field-label full">
              Review Comments
              <textarea
                className="field-input"
                rows={2}
                placeholder="Explain approval, correction request, or rejection reason..."
                value={comments}
                onChange={(e) => setComments(e.target.value)}
              />
            </label>
            <div className="field-label full">
              <button type="submit" className="btn btn-primary" disabled={busy}>
                {busy ? (
                  <>
                    <Loader2 size={15} /> Submitting Decision...
                  </>
                ) : (
                  <>
                    <CheckCircle2 size={15} /> Submit Review Decision
                  </>
                )}
              </button>
            </div>
          </form>

          <div>
            <h3
              style={{
                fontSize: "0.85rem",
                margin: "0 0 0.65rem",
                color: "var(--text-secondary)",
              }}
            >
              Review History ({invoice.reviews.length})
            </h3>
            {invoice.reviews.length === 0 ? (
              <div className="empty-state" style={{ padding: "1.25rem" }}>
                No human review decisions recorded yet.
              </div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
                {invoice.reviews.map((rev) => (
                  <div
                    key={rev.id}
                    style={{
                      padding: "0.75rem",
                      border: "1px solid var(--border)",
                      borderRadius: "8px",
                      background: "var(--bg-app)",
                    }}
                  >
                    <div
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        gap: "0.5rem",
                        fontSize: "0.82rem",
                      }}
                    >
                      <strong style={{ textTransform: "capitalize" }}>
                        {rev.decision.replace(/_/g, " ")}
                      </strong>
                      <span style={{ color: "var(--text-muted)" }}>
                        {new Date(rev.created_at).toLocaleString()}
                      </span>
                    </div>
                    <div
                      style={{
                        fontSize: "0.78rem",
                        color: "var(--text-muted)",
                        marginTop: "0.15rem",
                      }}
                    >
                      Reviewer ID: <span className="mono">{rev.reviewer_user_id.slice(0, 8)}…</span>
                    </div>
                    <div style={{ fontSize: "0.85rem", marginTop: "0.35rem" }}>
                      {rev.comments ?? "No comments provided."}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
