import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  FileWarning,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import type { LifecycleStatus, VerificationStatus } from "../types";

export function VerificationBadge({ status }: { status: VerificationStatus }) {
  if (status === "passed") {
    return (
      <span className="status-badge badge-passed">
        <CheckCircle2 size={13} /> Passed
      </span>
    );
  }
  if (status === "needs_review") {
    return (
      <span className="status-badge badge-warning">
        <AlertTriangle size={13} /> Needs Review
      </span>
    );
  }
  return (
    <span className="status-badge badge-danger">
      <XCircle size={13} /> Invalid
    </span>
  );
}

const LIFECYCLE_LABELS: Record<LifecycleStatus, string> = {
  draft: "Draft",
  in_review: "In Review",
  approved: "Approved",
  exported: "Exported",
  paid: "Paid",
  superseded: "Superseded",
  void: "Void",
};

export function LifecycleBadge({ status }: { status: LifecycleStatus }) {
  const cls =
    status === "approved" || status === "paid" || status === "exported"
      ? "badge-passed"
      : status === "in_review"
      ? "badge-accent"
      : status === "void"
      ? "badge-danger"
      : "badge-neutral";

  return (
    <span className={`status-badge ${cls}`}>{LIFECYCLE_LABELS[status]}</span>
  );
}

export function IntakeStatusBadge({ status }: { status: string }) {
  if (status === "completed") {
    return (
      <span className="status-badge badge-passed">
        <CheckCircle2 size={13} /> Completed
      </span>
    );
  }
  if (status === "duplicate_quarantined") {
    return (
      <span className="status-badge badge-warning">
        <ShieldAlert size={13} /> Duplicate Quarantined
      </span>
    );
  }
  if (status === "processing_failed") {
    return (
      <span className="status-badge badge-danger">
        <FileWarning size={13} /> Processing Failed
      </span>
    );
  }
  if (status === "processing") {
    return (
      <span className="status-badge badge-accent">
        <Clock size={13} /> Processing
      </span>
    );
  }
  return (
    <span className="status-badge badge-neutral">
      <Clock size={13} /> Received
    </span>
  );
}
