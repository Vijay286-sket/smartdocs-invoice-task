import { useCallback, useEffect, useMemo, useState } from "react";
import { Loader2, X } from "lucide-react";
import {
  fetchIntakes,
  fetchInvoiceDetail,
  fetchInvoices,
  submitInvoiceReview,
  updateInvoiceFields,
  uploadInvoicePdf,
} from "./api";
import { ActivityView } from "./components/ActivityView";
import { Header } from "./components/Header";
import { InvoiceDetailPanel } from "./components/InvoiceDetailPanel";
import { InvoiceTable } from "./components/InvoiceTable";
import { OverviewView } from "./components/OverviewView";
import { Sidebar, type NavSection } from "./components/Sidebar";
import { UploadView } from "./components/UploadView";
import type {
  InvoiceCorrection,
  InvoiceDetail,
  InvoiceIntake,
  InvoiceSummary,
  ReviewDecision,
  UploadInvoiceResponse,
} from "./types";

const SECTION_TITLES: Record<NavSection, string> = {
  overview: "Operations Overview",
  invoices: "All Invoices",
  needs_review: "Needs Review & Exceptions",
  upload: "Upload Invoice",
  activity: "Activity & Intake History",
};

export function App() {
  const [activeSection, setActiveSection] = useState<NavSection>("overview");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");

  const [invoices, setInvoices] = useState<InvoiceSummary[]>([]);
  const [intakes, setIntakes] = useState<InvoiceIntake[]>([]);
  const [selectedInvoice, setSelectedInvoice] = useState<InvoiceDetail | null>(
    null
  );
  const [lastUploadResult, setLastUploadResult] =
    useState<UploadInvoiceResponse | null>(null);

  const [initialLoading, setInitialLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const refreshLists = useCallback(async () => {
    const [invList, intakeList] = await Promise.all([
      fetchInvoices(),
      fetchIntakes(),
    ]);
    setInvoices(invList);
    setIntakes(intakeList);
  }, []);

  useEffect(() => {
    refreshLists()
      .catch((e: Error) => setError(e.message))
      .finally(() => setInitialLoading(false));
  }, [refreshLists]);

  const filteredInvoices = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return invoices.filter((inv) => {
      if (!q) return true;
      return (
        (inv.invoice_number ?? "").toLowerCase().includes(q) ||
        (inv.supplier_name ?? inv.vendor_name ?? "").toLowerCase().includes(q) ||
        inv.verification_status.toLowerCase().includes(q)
      );
    });
  }, [invoices, searchQuery]);

  const filteredIntakes = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return intakes;
    return intakes.filter(
      (item) =>
        item.original_filename.toLowerCase().includes(q) ||
        item.intake_status.toLowerCase().includes(q)
    );
  }, [intakes, searchQuery]);

  const attentionInvoices = useMemo(
    () =>
      filteredInvoices.filter(
        (inv) =>
          inv.lifecycle_status === "in_review" &&
          inv.verification_status !== "passed"
      ),
    [filteredInvoices]
  );

  const attentionCount = useMemo(
    () =>
      invoices.filter(
        (inv) =>
          inv.lifecycle_status === "in_review" &&
          inv.verification_status !== "passed"
      ).length,
    [invoices]
  );

  async function handleSelectInvoice(invoiceId: string) {
    setError(null);
    setSuccessMsg(null);
    setBusy(true);
    try {
      const detail = await fetchInvoiceDetail(invoiceId);
      setSelectedInvoice(detail);
      if (activeSection === "overview" || activeSection === "upload" || activeSection === "activity") {
        setActiveSection("invoices");
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function handleUpload(file: File) {
    setBusy(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const res = await uploadInvoicePdf(file);
      setLastUploadResult(res);
      await refreshLists();
      if (res.invoice) {
        setSelectedInvoice(res.invoice);
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveCorrection(payload: InvoiceCorrection) {
    if (!selectedInvoice) return;
    setBusy(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const updated = await updateInvoiceFields(selectedInvoice.id, payload);
      setSelectedInvoice(updated);
      await refreshLists();
      setSuccessMsg(
        `Correction saved. Verification status is now "${updated.verification_status}".`
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function handleSubmitReview(payload: {
    reviewer_email: string;
    reviewer_name: string;
    decision: ReviewDecision;
    comments?: string;
  }) {
    if (!selectedInvoice) return;
    setBusy(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const review = await submitInvoiceReview(selectedInvoice.id, payload);
      const updated = await fetchInvoiceDetail(selectedInvoice.id);
      setSelectedInvoice(updated);
      await refreshLists();
      setSuccessMsg(
        `Review recorded (${review.decision.replace(/_/g, " ")}). Lifecycle status is now "${updated.lifecycle_status}".`
      );
    } catch (e) {
      setError((e as Error).message);
      // A refused approval can still have refreshed the findings.
      await fetchInvoiceDetail(selectedInvoice.id)
        .then(setSelectedInvoice)
        .catch(() => undefined);
    } finally {
      setBusy(false);
    }
  }

  const showDetail =
    selectedInvoice !== null &&
    (activeSection === "invoices" || activeSection === "needs_review");

  return (
    <div className={`layout-root ${sidebarCollapsed ? "sidebar-collapsed" : ""}`}>
      <Sidebar
        activeSection={activeSection}
        needsReviewCount={attentionCount}
        mobileOpen={mobileMenuOpen}
        onSelect={(section) => {
          setActiveSection(section);
          setSelectedInvoice(null);
          setError(null);
          setSuccessMsg(null);
        }}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      <div className="main-wrapper">
        <Header
          title={SECTION_TITLES[activeSection]}
          searchQuery={searchQuery}
          attentionCount={attentionCount}
          sidebarCollapsed={sidebarCollapsed}
          onSearchChange={setSearchQuery}
          onOpenMenu={() => setMobileMenuOpen(true)}
          onToggleSidebar={() => setSidebarCollapsed((c) => !c)}
          onOpenAttention={() => setActiveSection("needs_review")}
        />

        <main className="content-area">
          {error && (
            <div className="alert-banner error" role="alert">
              <span>{error}</span>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setError(null)}
                aria-label="Dismiss error"
              >
                <X size={14} />
              </button>
            </div>
          )}

          {successMsg && (
            <div className="alert-banner success" role="status">
              <span>{successMsg}</span>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setSuccessMsg(null)}
                aria-label="Dismiss message"
              >
                <X size={14} />
              </button>
            </div>
          )}

          {initialLoading ? (
            <div className="surface-card empty-state">
              <Loader2 size={24} style={{ marginBottom: "0.5rem" }} />
              <div>Loading SmartDocs workspace...</div>
            </div>
          ) : (
            <>
              {activeSection === "overview" && (
                <OverviewView
                  invoices={filteredInvoices}
                  intakes={filteredIntakes}
                  selectedInvoiceId={selectedInvoice?.id ?? null}
                  onSelectInvoice={handleSelectInvoice}
                  onNavigateUpload={() => setActiveSection("upload")}
                  onNavigateAll={() => setActiveSection("invoices")}
                />
              )}

              {(activeSection === "invoices" ||
                activeSection === "needs_review") && (
                <div>
                  {!showDetail && <section className="surface-card">
                    <div className="card-header">
                      <div>
                        <h2 className="card-title">
                          {activeSection === "needs_review"
                            ? `Exceptions & Review Queue (${attentionInvoices.length})`
                            : `Extracted Invoices (${filteredInvoices.length})`}
                        </h2>
                        <p className="card-subtitle">
                          Select a row to inspect extracted fields, findings,
                          and review history.
                        </p>
                      </div>
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        onClick={() => setActiveSection("upload")}
                      >
                        Upload Invoice
                      </button>
                    </div>

                    <InvoiceTable
                      invoices={
                        activeSection === "needs_review"
                          ? attentionInvoices
                          : filteredInvoices
                      }
                      selectedInvoiceId={selectedInvoice?.id ?? null}
                      emptyMessage={
                        activeSection === "needs_review"
                          ? "No invoices currently require review."
                          : "No invoices match your search."
                      }
                      onSelectInvoice={handleSelectInvoice}
                    />
                  </section>}

                  {showDetail && selectedInvoice && (
                    <InvoiceDetailPanel
                      invoice={selectedInvoice}
                      busy={busy}
                      onBack={() => setSelectedInvoice(null)}
                      onSaveCorrection={handleSaveCorrection}
                      onSubmitReview={handleSubmitReview}
                      onOpenInvoice={handleSelectInvoice}
                    />
                  )}
                </div>
              )}

              {activeSection === "upload" && (
                <UploadView
                  busy={busy}
                  lastResult={lastUploadResult}
                  onUpload={handleUpload}
                  onInspectInvoice={handleSelectInvoice}
                />
              )}

              {activeSection === "activity" && (
                <ActivityView
                  intakes={filteredIntakes}
                  onInspectInvoice={handleSelectInvoice}
                />
              )}
            </>
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
