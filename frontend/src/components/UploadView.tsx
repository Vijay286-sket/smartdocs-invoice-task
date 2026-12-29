import { useRef, useState, type DragEvent, type FormEvent } from "react";
import { CheckCircle2, FileText, Loader2, UploadCloud } from "lucide-react";
import type { UploadInvoiceResponse } from "../types";
import { VerificationOutcomeCard } from "./VerificationOutcomeCard";

const MAX_BYTES = 10 * 1024 * 1024;

interface UploadViewProps {
  busy: boolean;
  lastResult: UploadInvoiceResponse | null;
  onUpload: (file: File) => Promise<void>;
  onInspectInvoice: (invoiceId: string) => void;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function UploadView({
  busy,
  lastResult,
  onUpload,
  onInspectInvoice,
}: UploadViewProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  function handleFilePick(file: File | null) {
    setLocalError(null);
    if (!file) {
      setSelectedFile(null);
      return;
    }
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setLocalError("Only .pdf files are supported.");
      setSelectedFile(null);
      return;
    }
    if (file.size === 0) {
      setLocalError("The selected PDF file is empty.");
      setSelectedFile(null);
      return;
    }
    if (file.size > MAX_BYTES) {
      setLocalError("File exceeds the 10 MB maximum upload limit.");
      setSelectedFile(null);
      return;
    }
    setSelectedFile(file);
  }

  function handleDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files?.[0] ?? null;
    handleFilePick(file);
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!selectedFile || busy) return;
    await onUpload(selectedFile);
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
      <section className="surface-card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Upload Supplier Invoice PDF</h2>
            <p className="card-subtitle">
              SHA-256 intake tracking, PyMuPDF text extraction, and
              deterministic verification (10 MB max).
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit}>
          <div
            className={`dropzone ${dragging ? "dragging" : ""}`}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={handleDrop}
          >
            <div className="dropzone-icon">
              <UploadCloud size={24} />
            </div>
            <div>
              <div style={{ fontWeight: 600, color: "var(--text-primary)" }}>
                Drag and drop a PDF invoice here
              </div>
              <div style={{ fontSize: "0.82rem", color: "var(--text-muted)", maxWidth: "480px" }}>
                Upload digital or scanned PDF invoices (up to 10 MB). SmartDocs
                automatically reads the invoice details for you.
              </div>
              <div style={{ fontSize: "0.76rem", color: "var(--text-muted)", marginTop: "0.2rem" }}>
                If a scan is blurry or hard to read, it will be flagged for your
                team to review.
              </div>
            </div>

            <input
              ref={inputRef}
              type="file"
              accept=".pdf,application/pdf"
              style={{ display: "none" }}
              onChange={(e) => handleFilePick(e.target.files?.[0] ?? null)}
            />

            <div style={{ display: "flex", gap: "0.65rem", flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => inputRef.current?.click()}
                disabled={busy}
              >
                Browse Files
              </button>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={!selectedFile || busy}
              >
                {busy ? (
                  <>
                    <Loader2 size={15} /> Processing PDF...
                  </>
                ) : (
                  "Upload & Verify"
                )}
              </button>
            </div>

            {selectedFile && (
              <div
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "0.5rem",
                  padding: "0.4rem 0.75rem",
                  background: "var(--bg-surface)",
                  border: "1px solid var(--border)",
                  borderRadius: "8px",
                  fontSize: "0.82rem",
                }}
              >
                <FileText size={15} color="var(--accent)" />
                <strong>{selectedFile.name}</strong>
                <span style={{ color: "var(--text-muted)" }}>
                  ({formatBytes(selectedFile.size)})
                </span>
              </div>
            )}
          </div>
        </form>

        {localError && (
          <div className="alert-banner error" style={{ marginTop: "1rem" }}>
            <span>{localError}</span>
          </div>
        )}
      </section>

      {lastResult && (
        <section className="surface-card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Upload &amp; Verification Outcome</h2>
              <p className="card-subtitle">{lastResult.message}</p>
            </div>
            {lastResult.invoice && (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => onInspectInvoice(lastResult.invoice!.id)}
              >
                <CheckCircle2 size={14} /> Open in Inspection &amp; Review
              </button>
            )}
          </div>

          <VerificationOutcomeCard
            verificationStatus={
              lastResult.verification?.verification_status ??
              lastResult.invoice?.verification_status ??
              "invalid"
            }
            reasons={
              lastResult.verification?.reasons ??
              lastResult.invoice?.verification_reasons ??
              []
            }
            invoice={lastResult.invoice}
            intake={lastResult.intake}
            isDuplicate={lastResult.is_duplicate}
            onGoToCorrection={
              lastResult.invoice
                ? () => onInspectInvoice(lastResult.invoice!.id)
                : undefined
            }
            onGoToReview={
              lastResult.invoice
                ? () => onInspectInvoice(lastResult.invoice!.id)
                : undefined
            }
          />
        </section>
      )}
    </div>
  );
}
