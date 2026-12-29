import { Eye, FileText } from "lucide-react";
import { formatMoney } from "../format";
import type { InvoiceSummary } from "../types";
import { LifecycleBadge, VerificationBadge } from "./StatusBadge";

interface InvoiceTableProps {
  invoices: InvoiceSummary[];
  selectedInvoiceId: string | null;
  emptyMessage?: string;
  onSelectInvoice: (invoiceId: string) => void;
}

export function InvoiceTable({
  invoices,
  selectedInvoiceId,
  emptyMessage = "No invoices found. Upload an invoice to begin verification.",
  onSelectInvoice,
}: InvoiceTableProps) {
  if (invoices.length === 0) {
    return (
      <div className="empty-state">
        <FileText size={28} style={{ marginBottom: "0.5rem", opacity: 0.5 }} />
        <div>{emptyMessage}</div>
      </div>
    );
  }

  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            <th>Invoice Number</th>
            <th>Supplier</th>
            <th>Invoice Date</th>
            <th>Amount</th>
            <th>Verification</th>
            <th>Lifecycle</th>
            <th>Action</th>
          </tr>
        </thead>
        <tbody>
          {invoices.map((inv) => {
            const isSelected = selectedInvoiceId === inv.id;
            return (
              <tr
                key={inv.id}
                className={isSelected ? "selected-row" : ""}
                onClick={() => onSelectInvoice(inv.id)}
              >
                <td>
                  <strong>{inv.invoice_number ?? "Not found"}</strong>
                </td>
                <td>
                  {inv.supplier_name ?? (
                    <span style={{ color: "var(--text-muted)" }}>
                      {inv.vendor_name ?? "Supplier not found"} (not registered)
                    </span>
                  )}
                </td>
                <td>{inv.invoice_date ?? "Not found"}</td>
                <td className="mono">
                  {formatMoney(inv.currency, inv.total_amount)}
                </td>
                <td>
                  <VerificationBadge status={inv.verification_status} />
                </td>
                <td>
                  <LifecycleBadge status={inv.lifecycle_status} />
                </td>
                <td>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={(e) => {
                      e.stopPropagation();
                      onSelectInvoice(inv.id);
                    }}
                  >
                    <Eye size={13} /> Inspect
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
