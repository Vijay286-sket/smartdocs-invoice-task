import { useEffect, useState, type FormEvent } from "react";
import { ArrowLeft, CheckCircle2, Loader2, Plus, Trash2 } from "lucide-react";
import { documentUrl } from "../api";
import { formatAmount, formatMoney } from "../format";
import type {
  InvoiceCorrection,
  InvoiceDetail,
  LineItemInput,
  ReviewDecision,
} from "../types";
import { LifecycleBadge, VerificationBadge } from "./StatusBadge";
import { AISecondReaderPanel } from "./AISecondReaderPanel";
import { VerificationOutcomeCard } from "./VerificationOutcomeCard";

type DetailTab = "findings" | "line_items" | "correct" | "review";

interface InvoiceDetailPanelProps {
  invoice: InvoiceDetail;
  busy: boolean;
  onBack?: () => void;
  onSaveCorrection: (payload: InvoiceCorrection) => Promise<void>;
  onSubmitReview: (payload: {
    reviewer_email: string;
    reviewer_name: string;
    decision: ReviewDecision;
    comments?: string;
  }) => Promise<void>;
  onOpenInvoice: (invoiceId: string) => void;
}

const FIELDS = [
  { name: "vendor_name", label: "Supplier Name", type: "text" },
  { name: "vendor_tax_id", label: "Supplier Tax ID", type: "text" },
  { name: "invoice_number", label: "Invoice Number", type: "text" },
  { name: "currency", label: "Currency (e.g. AUD)", type: "text" },
  { name: "invoice_date", label: "Invoice Date", type: "date" },
  { name: "due_date", label: "Due Date (optional)", type: "date" },
  { name: "subtotal", label: "Subtotal", type: "amount" },
  { name: "tax_amount", label: "Tax Amount", type: "amount" },
  { name: "total_amount", label: "Total Amount", type: "amount" },
] as const;

const LINE_FIELDS = [
  { name: "description", label: "Description" },
  { name: "quantity", label: "Qty" },
  { name: "unit_price", label: "Unit Price" },
  { name: "tax_amount", label: "Tax" },
  { name: "line_total", label: "Line Total" },
] as const;

type FieldValues = Record<(typeof FIELDS)[number]["name"], string>;

function fieldValues(invoice: InvoiceDetail): FieldValues {
  return Object.fromEntries(
    FIELDS.map((f) => [f.name, invoice[f.name] ?? ""])
  ) as FieldValues;
}

function lineValues(invoice: InvoiceDetail): LineItemInput[] {
  return invoice.line_items.map(
    ({ description, quantity, unit_price, tax_amount, line_total }) => ({
      description,
      quantity,
      unit_price,
      tax_amount,
      line_total,
    })
  );
}

export function InvoiceDetailPanel({
  invoice,
  busy,
  onBack,
  onSaveCorrection,
  onSubmitReview,
  onOpenInvoice,
}: InvoiceDetailPanelProps) {
  const [activeTab, setActiveTab] = useState<DetailTab>("findings");

  const [fields, setFields] = useState(() => fieldValues(invoice));
  const [lines, setLines] = useState(() => lineValues(invoice));
  const [actorEmail, setActorEmail] = useState("clerk@council.local");
  const [correctionReason, setCorrectionReason] = useState("");

  const [reviewerEmail, setReviewerEmail] = useState("supervisor@council.local");
  const [reviewerName, setReviewerName] = useState("Finance Supervisor");
  const [decision, setDecision] = useState<ReviewDecision | "">("");
  const [comments, setComments] = useState("");

  const editable = invoice.lifecycle_status === "in_review";
  const reviewable = editable || invoice.lifecycle_status === "approved";
  const canApprove = editable && invoice.verification_status !== "invalid";
  const commentRequired =
    decision !== "approved" || invoice.verification_status !== "passed";

  useEffect(() => {
    setFields(fieldValues(invoice));
    setLines(lineValues(invoice));
    setCorrectionReason("");
    setDecision("");
  }, [invoice]);

  useEffect(() => setActiveTab("findings"), [invoice.id]);

  function changeLine(index: number, name: keyof LineItemInput, value: string) {
    setLines((current) =>
      current.map((line, i) => (i === index ? { ...line, [name]: value } : line))
    );
  }

  async function handleCorrectionSubmit(e: FormEvent) {
    e.preventDefault();
    // Send only what changed, so the audit log shows exactly what a person touched.
    const original = fieldValues(invoice);
    const changes = Object.fromEntries(
      FIELDS.filter((f) => fields[f.name] !== original[f.name]).map((f) => [
        f.name,
        fields[f.name].trim() || null,
      ])
    );
    const linesChanged =
      JSON.stringify(lines) !== JSON.stringify(lineValues(invoice));
    await onSaveCorrection({
      ...changes,
      ...(linesChanged ? { line_items: lines } : {}),
      actor_email: actorEmail,
      reason: correctionReason,
    });
  }

  async function handleReviewSubmit(e: FormEvent) {
    e.preventDefault();
    if (!decision) return;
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
            <h2 className="card-title">Invoice {invoice.invoice_number ?? "(number not found)"}</h2>
            <p className="card-subtitle">
              {invoice.supplier_name ??
                `${invoice.vendor_name ?? "Supplier not found"} (not registered)`}
              {invoice.revision_seq > 1 && ` · Version ${invoice.revision_seq}`}
            </p>
          </div>
        </div>
        <div style={{ display: "flex", gap: "0.45rem", flexWrap: "wrap" }}>
          <VerificationBadge status={invoice.verification_status} />
          <LifecycleBadge status={invoice.lifecycle_status} />
        </div>
      </div>

      <div className="document-workspace">
        <div className="document-pane">
          {invoice.has_document ? (
            <>
              <object
                key={invoice.id}
                data={documentUrl(invoice.id)}
                aria-label="Original invoice document"
              />
              <a href={documentUrl(invoice.id)} target="_blank" rel="noreferrer">
                Open the original in a new tab
              </a>
            </>
          ) : (
            <div className="empty-state">
              The original file is not stored for this invoice.
            </div>
          )}
        </div>
        <div>
      {/* A. Invoice Summary */}
      <div className="summary-grid">
        <div>
          <div className="summary-label">Invoice Date</div>
          <div className="summary-val">{invoice.invoice_date ?? "Not found"}</div>
        </div>
        <div>
          <div className="summary-label">Due Date</div>
          <div className="summary-val">{invoice.due_date ?? "Not shown"}</div>
        </div>
        <div>
          <div className="summary-label">Subtotal / Tax</div>
          <div className="summary-val mono">
            {formatAmount(invoice.subtotal)} + {formatAmount(invoice.tax_amount)}
          </div>
        </div>
        <div>
          <div className="summary-label">Total Amount</div>
          <div className="summary-val mono">
            {formatMoney(invoice.currency, invoice.total_amount)}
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
        <>
          <VerificationOutcomeCard
            verificationStatus={invoice.verification_status}
            reasons={invoice.verification_reasons}
            invoice={invoice}
            onGoToCorrection={editable ? () => setActiveTab("correct") : undefined}
            onGoToReview={reviewable ? () => setActiveTab("review") : undefined}
          />
          <AISecondReaderPanel meta={invoice.extraction_meta} />
        </>
      )}

      {activeTab === "findings" && invoice.duplicate_matches.length > 0 && (
        <div style={{ marginTop: "1rem" }}>
          <h3 className="card-title">Compare with matching invoices</h3>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Field</th>
                  <th>This invoice</th>
                  {invoice.duplicate_matches.map((m) => (
                    <th key={m.id}>
                      {m.candidate && (
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => onOpenInvoice(m.candidate!.id)}
                        >
                          Open match
                        </button>
                      )}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {(
                  [
                    ["Supplier", "vendor_name"],
                    ["Number", "invoice_number"],
                    ["Date", "invoice_date"],
                    ["Currency", "currency"],
                    ["Subtotal", "subtotal"],
                    ["Tax", "tax_amount"],
                    ["Total", "total_amount"],
                    ["Status", "lifecycle_status"],
                  ] as const
                ).map(([label, name]) => (
                  <tr key={name} style={{ cursor: "default" }}>
                    <td>{label}</td>
                    <td>{invoice[name] ?? "Not found"}</td>
                    {invoice.duplicate_matches.map((m) => {
                      const other = m.candidate?.[name] ?? null;
                      const differs = other !== invoice[name];
                      return (
                        <td key={m.id} className={differs ? "cell-differs" : ""}>
                          {other ?? "Not found"}
                          {differs && " (differs)"}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* C. Extracted Line Items */}
      {activeTab === "line_items" && (
        <div>
          {invoice.line_items.length === 0 ? (
            <div className="empty-state">
              No structured line items were read from this document.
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
                      <td className="mono">{Number(li.quantity)}</td>
                      <td className="mono">{formatAmount(li.unit_price)}</td>
                      <td className="mono">{formatAmount(li.tax_amount)}</td>
                      <td className="mono">
                        <strong>{formatAmount(li.line_total)}</strong>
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
      {activeTab === "correct" && !editable && (
        <div className="empty-state">
          This invoice is {invoice.lifecycle_status.replace(/_/g, " ")} and cannot
          be edited. An approved invoice must first be returned for correction.
        </div>
      )}
      {activeTab === "correct" && editable && (
        <form onSubmit={handleCorrectionSubmit} className="form-grid">
          {FIELDS.map((f) => (
            <label key={f.name} className="field-label">
              {f.label}
              <input
                className="field-input"
                type={f.type === "date" ? "date" : "text"}
                inputMode={f.type === "amount" ? "decimal" : undefined}
                maxLength={f.name === "currency" ? 3 : undefined}
                value={fields[f.name]}
                placeholder="Not found"
                onChange={(e) =>
                  setFields((current) => ({ ...current, [f.name]: e.target.value }))
                }
              />
            </label>
          ))}

          <div className="field-label full">
            Line Items
            {lines.map((line, index) => (
              <div key={index} className="line-edit-row">
                {LINE_FIELDS.map((f) => (
                  <input
                    key={f.name}
                    className="field-input"
                    aria-label={`Line ${index + 1} ${f.label}`}
                    placeholder={f.label}
                    value={line[f.name]}
                    onChange={(e) => changeLine(index, f.name, e.target.value)}
                    required
                  />
                ))}
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  aria-label={`Remove line ${index + 1}`}
                  onClick={() => setLines((c) => c.filter((_, i) => i !== index))}
                >
                  <Trash2 size={14} />
                </button>
              </div>
            ))}
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              style={{ justifySelf: "start", alignSelf: "flex-start" }}
              onClick={() =>
                setLines((c) => [
                  ...c,
                  { description: "", quantity: "1", unit_price: "", tax_amount: "0", line_total: "" },
                ])
              }
            >
              <Plus size={14} /> Add line
            </button>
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
              placeholder="e.g. Total misread by the scan"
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
          {!reviewable && (
            <div className="empty-state">
              This invoice is {invoice.lifecycle_status.replace(/_/g, " ")}. No
              further decision is possible.
            </div>
          )}
          {reviewable && <form onSubmit={handleReviewSubmit} className="form-grid">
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
                required
              >
                <option value="" disabled>
                  Choose a decision
                </option>
                {canApprove && <option value="approved">Approved</option>}
                <option value="returned_for_correction">
                  Returned for Correction
                </option>
                {editable && <option value="rejected">Rejected</option>}
              </select>
              {editable && !canApprove && (
                <span>Approval is blocked until the errors are fixed.</span>
              )}
            </label>
            <label className="field-label full">
              Review Comments
              <textarea
                className="field-input"
                rows={2}
                placeholder="Explain approval, correction request, or rejection reason..."
                value={comments}
                required={commentRequired}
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
          </form>}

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
        </div>
      </div>
    </section>
  );
}
