import { useEffect, useState } from "react";

const BOTTOM_NAV_ITEMS = [
  { id: "settings", label: "Favourite dishes", shortLabel: "🍽️", ariaLabel: "Favourite dishes" },
  { id: "orders", label: "Orders", shortLabel: "🧾", ariaLabel: "Orders" },
  { id: "group", label: "Group", shortLabel: "👥", ariaLabel: "Group" },
  { id: "signout", label: "Sign out", shortLabel: null, ariaLabel: "Sign out" },
];

function SignOutIcon() {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M15 4H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h9" />
      <path d="M10 12h10" />
      <path d="m16 8 4 4-4 4" />
    </svg>
  );
}

export default function Sidebar({
  activeView,
  open,
  conversations,
  activeThreadId,
  onClose,
  onNewChat,
  onSelectThread,
  onNavigate,
  onOpenSettings,
  onSignOut,
}) {
  const [searchQuery, setSearchQuery] = useState("");

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    const onKeyDown = (event) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  const query = searchQuery.trim().toLowerCase();
  const filteredConversations = (Array.isArray(conversations) ? conversations : []).filter(
    (item) => {
      if (!query) return true;
      return (
        item.title.toLowerCase().includes(query) ||
        item.messages.some((m) => String(m.content ?? "").toLowerCase().includes(query))
      );
    },
  );

  function handleBottomSelect(id) {
    if (id === "orders") {
      onNavigate("/orders");
    } else if (id === "group") {
      onNavigate("/group");
    } else if (id === "settings") {
      onOpenSettings();
    } else if (id === "signout") {
      onSignOut();
    }
    onClose();
  }

  return (
    <nav
      className={`sidebar${open ? " sidebar-open" : ""}`}
      aria-label="Main navigation"
    >
      <div className="sidebar-mobile-header">
        <span className="sidebar-brand">Twiggy</span>
        <button
          type="button"
          className="sidebar-close-btn"
          onClick={onClose}
          aria-label="Close menu"
        >
          Close
        </button>
      </div>

      {/* Top: New chat */}
      <div className="sidebar-top">
        <button
          type="button"
          className={`sidebar-item sidebar-new-chat${activeView === "chat" && !activeThreadId ? " is-active" : ""}`}
          aria-current={activeView === "chat" ? "page" : undefined}
          aria-label="New chat"
          title="New chat"
          onClick={() => {
            onNewChat?.();
            onClose();
          }}
        >
          <span className="sidebar-icon" aria-hidden="true">💬</span>
          <span className="sidebar-label">New chat</span>
        </button>

        {/* Below New chat: Search */}
        <div className="sidebar-search">
          <label className="visually-hidden" htmlFor="sidebar-search-input">
            Search conversations
          </label>
          <input
            id="sidebar-search-input"
            type="search"
            placeholder="Search chats…"
            value={searchQuery}
            onChange={(event) => setSearchQuery(event.target.value)}
          />
        </div>
      </div>

      {/* Middle: Conversation history */}
      <div className="sidebar-history" aria-label="Conversation history">
        {filteredConversations.length === 0 ? (
          <p className="sidebar-history-empty">
            {query ? "No matching chats" : "No chats yet"}
          </p>
        ) : (
          <ul className="sidebar-history-list">
            {filteredConversations.map((conv) => {
              const isSelected = activeView === "chat" && activeThreadId === conv.thread_id;
              return (
                <li key={conv.thread_id}>
                  <button
                    type="button"
                    className={`sidebar-history-item${isSelected ? " is-active" : ""}`}
                    aria-current={isSelected ? "true" : undefined}
                    title={conv.title}
                    onClick={() => {
                      onSelectThread?.(conv);
                      onClose();
                    }}
                  >
                    <span className="sidebar-label">{conv.title}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      {/* Bottom: Remaining options */}
      <ul className="sidebar-list sidebar-bottom">
        {BOTTOM_NAV_ITEMS.map((item) => {
          const isCurrent = item.id === activeView;
          return (
            <li key={item.id}>
              <button
                type="button"
                className={`sidebar-item${isCurrent ? " is-active" : ""}`}
                aria-current={isCurrent ? "page" : undefined}
                aria-label={item.ariaLabel}
                title={item.label}
                onClick={() => handleBottomSelect(item.id)}
              >
                <span className="sidebar-icon" aria-hidden="true">
                  {item.id === "signout" ? <SignOutIcon /> : item.shortLabel}
                </span>
                <span className="sidebar-label">{item.label}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
