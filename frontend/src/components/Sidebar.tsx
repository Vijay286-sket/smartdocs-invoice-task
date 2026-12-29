import {
  AlertCircle,
  FileCheck2,
  FileText,
  History,
  LayoutDashboard,
  UploadCloud,
  X,
} from "lucide-react";

export type NavSection =
  | "overview"
  | "invoices"
  | "needs_review"
  | "upload"
  | "activity";

interface SidebarProps {
  activeSection: NavSection;
  needsReviewCount: number;
  mobileOpen: boolean;
  onSelect: (section: NavSection) => void;
  onCloseMobile: () => void;
}

export function Sidebar({
  activeSection,
  needsReviewCount,
  mobileOpen,
  onSelect,
  onCloseMobile,
}: SidebarProps) {
  const items: {
    id: NavSection;
    label: string;
    icon: typeof LayoutDashboard;
    badge?: number;
  }[] = [
    { id: "overview", label: "Overview", icon: LayoutDashboard },
    { id: "invoices", label: "All Invoices", icon: FileText },
    {
      id: "needs_review",
      label: "Needs Review",
      icon: AlertCircle,
      badge: needsReviewCount,
    },
    { id: "upload", label: "Upload Invoice", icon: UploadCloud },
    { id: "activity", label: "Activity & Intakes", icon: History },
  ];

  return (
    <>
      <div
        className={`sidebar-backdrop ${mobileOpen ? "open" : ""}`}
        onClick={onCloseMobile}
      />
      <aside className={`sidebar ${mobileOpen ? "open" : ""}`}>
        <div className="sidebar-brand">
          <div className="brand-mark">
            <div className="brand-icon">
              <FileCheck2 size={18} />
            </div>
            <span>SmartDocs</span>
          </div>
          <button
            type="button"
            className="icon-btn mobile-only"
            onClick={onCloseMobile}
            aria-label="Close navigation"
          >
            <X size={16} />
          </button>
        </div>

        <nav className="sidebar-nav" aria-label="Primary navigation">
          {items.map((item) => {
            const Icon = item.icon;
            const isActive = activeSection === item.id;
            return (
              <button
                key={item.id}
                type="button"
                className={`nav-item ${isActive ? "active" : ""}`}
                onClick={() => {
                  onSelect(item.id);
                  onCloseMobile();
                }}
              >
                <span className="nav-item-left">
                  <Icon size={17} />
                  <span>{item.label}</span>
                </span>
                {item.badge !== undefined && item.badge > 0 && (
                  <span className="nav-count">{item.badge}</span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="sidebar-footer">
          <div>City Council Accounts Payable</div>
          <div>Deterministic Verification MVP</div>
        </div>
      </aside>
    </>
  );
}
