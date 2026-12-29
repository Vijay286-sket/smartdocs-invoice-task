import { Bell, Menu, Search } from "lucide-react";

interface HeaderProps {
  title: string;
  searchQuery: string;
  attentionCount: number;
  onSearchChange: (q: string) => void;
  onOpenMenu: () => void;
  onOpenAttention: () => void;
}

export function Header({
  title,
  searchQuery,
  attentionCount,
  onSearchChange,
  onOpenMenu,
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
