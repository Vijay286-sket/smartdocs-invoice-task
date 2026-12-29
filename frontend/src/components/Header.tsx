import { Bell, Menu, PanelLeftClose, PanelLeftOpen, Search } from "lucide-react";

interface HeaderProps {
  title: string;
  searchQuery: string;
  attentionCount: number;
  sidebarCollapsed: boolean;
  onSearchChange: (q: string) => void;
  onOpenMenu: () => void;
  onToggleSidebar: () => void;
  onOpenAttention: () => void;
}

export function Header({
  title,
  searchQuery,
  attentionCount,
  sidebarCollapsed,
  onSearchChange,
  onOpenMenu,
  onToggleSidebar,
  onOpenAttention,
}: HeaderProps) {
  return (
    <header className="top-header">
      <div className="header-left">
        <button
          type="button"
          className="icon-btn mobile-only"
          onClick={onOpenMenu}
          aria-label="Open navigation"
        >
          <Menu size={18} />
        </button>
        <button
          type="button"
          className="icon-btn desktop-only"
          onClick={onToggleSidebar}
          title={sidebarCollapsed ? "Show sidebar" : "Hide sidebar"}
          aria-label={sidebarCollapsed ? "Show sidebar" : "Hide sidebar"}
        >
          {sidebarCollapsed ? (
            <PanelLeftOpen size={18} />
          ) : (
            <PanelLeftClose size={18} />
          )}
        </button>
        <h1 className="page-title">{title}</h1>
      </div>

      <div className="header-right">
        <div className="search-box">
          <Search size={15} className="search-icon" />
          <input
            type="search"
            className="search-input"
            placeholder="Search invoice # or supplier..."
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            aria-label="Search invoices"
          />
        </div>

        <button
          type="button"
          className="icon-btn"
          onClick={onOpenAttention}
          title={
            attentionCount > 0
              ? `${attentionCount} invoice(s) require review or attention`
              : "No pending exceptions"
          }
          aria-label="View invoices needing attention"
        >
          <Bell size={17} />
          {attentionCount > 0 && (
            <span className="notif-dot">{attentionCount}</span>
          )}
        </button>

        <div className="user-pill" title="Demo session">
          <span className="user-avatar">AP</span>
          <span className="user-pill-text">Demo Operator</span>
        </div>
      </div>
    </header>
  );
}
