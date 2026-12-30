import { Bot } from "lucide-react";
import type { ExtractionMeta } from "../types";

interface AISecondReaderPanelProps {
  meta?: ExtractionMeta;
}

const STATUS_LABELS: Record<string, { label: string; className: string }> = {
  used: { label: "Active", className: "badge-info" },
  failed: { label: "Unavailable (Fallback)", className: "badge-warning" },
  off: { label: "Disabled", className: "badge-neutral" },
};

function formatFieldName(field: string): string {
  return field.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function AISecondReaderPanel({ meta }: AISecondReaderPanelProps) {
  const status = meta?.ai_status ?? "off";
  const badge = STATUS_LABELS[status] ?? STATUS_LABELS.off;
  const provider = meta?.ai_provider
    ? meta.ai_model
      ? `${meta.ai_provider} (${meta.ai_model})`
      : meta.ai_provider
    : status === "off"
      ? "Not configured"
      : "Configured provider";

  const filled = meta?.ai_filled ?? [];
  const disputed = Object.entries(meta?.ai_disputed ?? {});

  return (
    <div className="card" style={{ marginTop: "1rem" }}>
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: "0.75rem",
          marginBottom: "0.75rem",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
          <Bot size={18} />
          <h3 className="card-title" style={{ margin: 0 }}>
            AI Second Reader
          </h3>
        </div>
        <span className={`badge ${badge.className}`}>{badge.label}</span>
      </div>

      <div className="outcome-meta-grid" style={{ marginBottom: "0.75rem" }}>
        <div>
          <div className="summary-label">Provider</div>
          <div className="summary-val">{provider}</div>
        </div>
        <div>
          <div className="summary-label">Status</div>
          <div className="summary-val" style={{ textTransform: "capitalize" }}>
            {status}
          </div>
        </div>
      </div>

      <div style={{ display: "grid", gap: "0.75rem" }}>
        <div>
          <div className="summary-label">Missing-Field Suggestions</div>
          {filled.length > 0 ? (
            <ul className="reason-list" style={{ marginTop: "0.35rem" }}>
              {filled.map((field) => (
                <li key={field} className="reason-item reason-warning">
                  <strong>{formatFieldName(field)}:</strong> filled from document text where rules parser left it empty.
                </li>
              ))}
            </ul>
          ) : (
            <div className="summary-val" style={{ color: "var(--text-muted)" }}>
              {status === "used"
                ? "None — no empty fields were filled by AI."
                : "No AI suggestions recorded."}
            </div>
          )}
        </div>

        <div>
          <div className="summary-label">Parser Disagreements</div>
          {disputed.length > 0 ? (
            <ul className="reason-list" style={{ marginTop: "0.35rem" }}>
              {disputed.map(([field, value]) => (
                <li key={field} className="reason-item reason-warning">
                  <strong>{formatFieldName(field)}:</strong> AI read{" "}
                  <span className="mono">{value}</span> (rules value preserved).
                </li>
              ))}
            </ul>
          ) : (
            <div className="summary-val" style={{ color: "var(--text-muted)" }}>
              None — no disagreements with the rules parser.
            </div>
          )}
        </div>
      </div>

      <p
        style={{
          margin: "0.75rem 0 0",
          fontSize: "12px",
          color: "var(--text-muted)",
        }}
      >
        AI never overwrites rules-parsed values. Verification and approval are always decided by deterministic rules and human review.
      </p>
    </div>
  );
}
