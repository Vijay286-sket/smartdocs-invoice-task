import {
  AlertTriangle,
  CheckCircle2,
  FileSpreadsheet,
  XCircle,
} from "lucide-react";
import type { InvoiceIntake, InvoiceSummary } from "../types";
import { InvoiceTable } from "./InvoiceTable";
import { IntakeStatusBadge } from "./StatusBadge";

interface OverviewViewProps {
  invoices: InvoiceSummary[];
  intakes: InvoiceIntake[];
  selectedInvoiceId: string | null;
  onSelectInvoice: (invoiceId: string) => void;
  onNavigateUpload: () => void;
  onNavigateAll: () => void;
}

export function OverviewView({
  invoices,
  intakes,
  selectedInvoiceId,
  onSelectInvoice,
  onNavigateUpload,
  onNavigateAll,
}: OverviewViewProps) {
  const total = invoices.length;
  const passed = invoices.filter((i) => i.verification_status === "passed").length;
  const needsReview = invoices.filter(
    (i) => i.verification_status === "needs_review"
  ).length;
  const invalid = invoices.filter((i) => i.verification_status === "invalid").length;

  const pct = (count: number) => (total > 0 ? (count / total) * 100 : 0);

  return (
    <>
      <section className="kpi-grid" aria-label="Verification summary metrics">
        <div className="kpi-card">
          <div className="kpi-top">
            <span>Total Invoices</span>
            <FileSpreadsheet size={16} />
          </div>
          <div className="kpi-value">{total}</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-top">
            <span>Passed Verification</span>
            <CheckCircle2 size={16} color="#059669" />
          </div>
          <div className="kpi-value">{passed}</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-top">
            <span>Needs Review</span>
            <AlertTriangle size={16} color="#d97706" />
          </div>
          <div className="kpi-value">{needsReview}</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-top">
            <span>Invalid Invoices</span>
            <XCircle size={16} color="#dc2626" />
          </div>
          <div className="kpi-value">{invalid}</div>
        </div>
      </section>

      {total > 0 && (
        <section className="surface-card">
          <div className="card-header" style={{ marginBottom: "0.25rem" }}>
            <h2 className="card-title">Verification Status Distribution</h2>
            <span className="card-subtitle">
              Derived from {total} persisted invoice{total === 1 ? "" : "s"}
            </span>
          </div>
          <div className="dist-bar" role="img" aria-label="Status distribution">
            <div
              className="dist-seg-passed"
              style={{ width: `${pct(passed)}%` }}
            />
            <div
              className="dist-seg-review"
              style={{ width: `${pct(needsReview)}%` }}
            />
            <div
              className="dist-seg-invalid"
              style={{ width: `${pct(invalid)}%` }}
            />
          </div>
          <div className="dist-legend">
            <span>
              <span className="legend-dot" style={{ background: "#10b981" }} />
              Passed ({passed})
            </span>
            <span>
              <span className="legend-dot" style={{ background: "#f59e0b" }} />
              Needs Review ({needsReview})
            </span>
            <span>
              <span className="legend-dot" style={{ background: "#ef4444" }} />
              Invalid ({invalid})
            </span>
          </div>
        </section>
      )}

      <div className="overview-grid">
        <section className="surface-card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Recent Invoices</h2>
              <p className="card-subtitle">
                Click any row to inspect findings and review history
              </p>
            </div>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={onNavigateAll}
            >
              View All
            </button>
          </div>
          <InvoiceTable
            invoices={invoices.slice(0, 6)}
            selectedInvoiceId={selectedInvoiceId}
            onSelectInvoice={onSelectInvoice}
          />
        </section>

        <section className="surface-card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Recent Intake Activity</h2>
              <p className="card-subtitle">
                Every upload attempt, including duplicates &amp; failures
              </p>
            </div>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={onNavigateUpload}
            >
              Upload PDF
            </button>
          </div>

          {intakes.length === 0 ? (
            <div className="empty-state">No intake attempts recorded yet.</div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Filename</th>
                    <th>Intake Status</th>
                  </tr>
                </thead>
                <tbody>
                  {intakes.slice(0, 7).map((item) => (
                    <tr
                      key={item.id}
                      onClick={() => {
                        if (item.invoice_id) onSelectInvoice(item.invoice_id);
                      }}
                      style={{
                        cursor: item.invoice_id ? "pointer" : "default",
                      }}
                    >
                      <td>
                        <div style={{ fontWeight: 500 }}>
                          {item.original_filename}
                        </div>
                        <div
                          className="mono"
                          style={{
                            fontSize: "0.72rem",
                            color: "var(--text-muted)",
                          }}
                        >
                          {new Date(item.received_at).toLocaleString()}
                        </div>
                      </td>
                      <td>
                        <IntakeStatusBadge status={item.intake_status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </>
  );
}
