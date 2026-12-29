import type {
  InvoiceDetail,
  InvoiceIntake,
  InvoiceReview,
  InvoiceSummary,
  ReviewDecision,
  UploadInvoiceResponse,
} from "./types";

const API_BASE =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, "") ??
  "http://localhost:8000";

async function handleJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Request failed");
  }
  return res.json() as Promise<T>;
}

export async function uploadInvoicePdf(
  file: File
): Promise<UploadInvoiceResponse> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${API_BASE}/api/v1/invoices/upload`, {
    method: "POST",
    body: form,
  });
  return handleJson<UploadInvoiceResponse>(res);
}

export async function fetchInvoices(): Promise<InvoiceSummary[]> {
  const res = await fetch(`${API_BASE}/api/v1/invoices`);
  return handleJson<InvoiceSummary[]>(res);
}

export async function fetchIntakes(): Promise<InvoiceIntake[]> {
  const res = await fetch(`${API_BASE}/api/v1/invoices/intakes`);
  return handleJson<InvoiceIntake[]>(res);
}

export async function fetchInvoiceDetail(
  invoiceId: string
): Promise<InvoiceDetail> {
  const res = await fetch(`${API_BASE}/api/v1/invoices/${invoiceId}`);
  return handleJson<InvoiceDetail>(res);
}

export async function updateInvoiceFields(
  invoiceId: string,
  payload: {
    invoice_number?: string;
    currency?: string;
    subtotal?: string;
    tax_amount?: string;
    total_amount?: string;
    actor_email: string;
    reason: string;
  }
): Promise<InvoiceDetail> {
  const res = await fetch(`${API_BASE}/api/v1/invoices/${invoiceId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleJson<InvoiceDetail>(res);
}

export async function submitInvoiceReview(
  invoiceId: string,
  payload: {
    reviewer_email: string;
    reviewer_name: string;
    decision: ReviewDecision;
    comments?: string;
  }
): Promise<InvoiceReview> {
  const res = await fetch(`${API_BASE}/api/v1/invoices/${invoiceId}/reviews`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleJson<InvoiceReview>(res);
}
