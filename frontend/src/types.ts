export type VerificationStatus = "passed" | "needs_review" | "invalid";
export type LifecycleStatus =
  | "draft"
  | "in_review"
  | "approved"
  | "exported"
  | "paid"
  | "superseded"
  | "void";
export type ReviewDecision =
  | "approved"
  | "rejected"
  | "returned_for_correction";

export interface VerificationReason {
  code: string;
  severity: "error" | "warning" | "info";
  message: string;
}

export interface InvoiceLineItem {
  id: string;
  invoice_id: string;
  description: string;
  quantity: string;
  unit_price: string;
  tax_amount: string;
  line_total: string;
}

export interface InvoiceReview {
  id: string;
  invoice_id: string;
  reviewer_user_id: string;
  decision: ReviewDecision;
  comments: string | null;
  created_at: string;
}

export interface InvoiceSummary {
  id: string;
  supplier_id: string | null;
  supplier_name: string | null;
  invoice_number: string;
  normalized_invoice_number: string;
  invoice_date: string;
  due_date: string | null;
  currency: string;
  subtotal: string;
  tax_amount: string;
  total_amount: string;
  document_sha256: string;
  lifecycle_status: LifecycleStatus;
  verification_status: VerificationStatus;
  invoice_group_id: string;
  revision_seq: number;
  created_at: string;
  updated_at: string;
}

export interface InvoiceDetail extends InvoiceSummary {
  line_items: InvoiceLineItem[];
  reviews: InvoiceReview[];
  verification_reasons: VerificationReason[];
}

export interface InvoiceIntake {
  id: string;
  document_sha256: string;
  original_filename: string;
  invoice_id: string | null;
  duplicate_of_intake_id: string | null;
  intake_status: string;
  received_at: string;
}

export interface UploadInvoiceResponse {
  intake: InvoiceIntake;
  invoice: InvoiceDetail | null;
  verification: {
    verification_status: VerificationStatus;
    reasons: VerificationReason[];
  } | null;
  is_duplicate: boolean;
  message: string;
}
