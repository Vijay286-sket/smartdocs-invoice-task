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
  vendor_name: string | null;
  invoice_number: string | null;
  invoice_date: string | null;
  due_date: string | null;
  currency: string | null;
  subtotal: string | null;
  tax_amount: string | null;
  total_amount: string | null;
  document_sha256: string;
  lifecycle_status: LifecycleStatus;
  verification_status: VerificationStatus;
  invoice_group_id: string;
  revision_seq: number;
  created_at: string;
  updated_at: string;
}

export interface MatchedInvoice {
  id: string;
  vendor_name: string | null;
  invoice_number: string | null;
  invoice_date: string | null;
  currency: string | null;
  subtotal: string | null;
  tax_amount: string | null;
  total_amount: string | null;
  lifecycle_status: LifecycleStatus;
}

export interface DuplicateMatch {
  id: string;
  match_type: string;
  reason_code: string;
  candidate: MatchedInvoice | null;
}

export type LineItemInput = Omit<InvoiceLineItem, "id" | "invoice_id">;

export interface InvoiceCorrection {
  vendor_name?: string | null;
  vendor_tax_id?: string | null;
  invoice_number?: string | null;
  invoice_date?: string | null;
  due_date?: string | null;
  currency?: string | null;
  subtotal?: string | null;
  tax_amount?: string | null;
  total_amount?: string | null;
  line_items?: LineItemInput[];
  actor_email: string;
  reason: string;
}

export interface ExtractionMeta {
  extraction_method?: string;
  ai_status?: "off" | "used" | "failed";
  ai_provider?: string | null;
  ai_model?: string | null;
  ai_filled?: string[];
  ai_disputed?: Record<string, string>;
  [key: string]: unknown;
}

export interface InvoiceDetail extends InvoiceSummary {
  vendor_tax_id: string | null;
  extraction_meta?: ExtractionMeta;
  has_document: boolean;
  duplicate_matches: DuplicateMatch[];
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
