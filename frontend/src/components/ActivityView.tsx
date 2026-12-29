import { Eye } from "lucide-react";
import type { InvoiceIntake } from "../types";
import { IntakeStatusBadge } from "./StatusBadge";

interface ActivityViewProps {
  intakes: InvoiceIntake[];
  onInspectInvoice: (invoiceId: string) => void;
}

export function ActivityView({ intakes, onInspectInvoice }: ActivityViewProps) {
  return (
    <section className="surface-card">
      <div className="card-header">
        <div>
          <h2 className="card-title">Intake &amp; Processing Activity</h2>
          <p className="card-subtitle">
            Immutable intake log preserving every upload attempt, duplicate
            quarantine, and extraction failure.
          </p>
        </div>
      </div>

      {intakes.length === 0 ? (
        <div className="empty-state">No intake activity recorded yet.</div>
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Received At</th>
                <th>Filename</th>
                <th>Document SHA-256</th>
                <th>Intake Status</th>
                <th>Linked Invoice</th>
              </tr>
            </thead>
            <tbody>
              {intakes.map((item) => (
                <tr key={item.id} style={{ cursor: "default" }}>
                  <td>{new Date(item.received_at).toLocaleString()}</td>
                  <td>
                    <strong>{item.original_filename}</strong>
                  </td>
                  <td className="mono">{item.document_sha256.slice(0, 16)}…</td>
                  <td>
                    <IntakeStatusBadge status={item.intake_status} />
                  </td>
                  <td>
                    {item.invoice_id ? (
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => onInspectInvoice(item.invoice_id!)}
                      >
                        <Eye size={13} /> Inspect
                      </button>
                    ) : (
                      <span style={{ color: "var(--text-muted)" }}>None</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
