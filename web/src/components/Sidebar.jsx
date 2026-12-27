import { useEffect, useState } from "react";

const BOTTOM_NAV_ITEMS = [
  { id: "suggestions", label: "Suggestions", icon: "sparkles", ariaLabel: "Suggestions" },
  { id: "orders", label: "Orders", icon: "orders", ariaLabel: "Orders" },
  { id: "group", label: "Group", icon: "group", ariaLabel: "Group" },
  { id: "signout", label: "Sign out", icon: null, ariaLabel: "Sign out" },
];

function SidebarIcon({ name }) {
  const paths = {
    chat: <><path d="M20 11.5a7.5 7.5 0 0 1-7.5 7.5H6l-3 2v-5.5A7.5 7.5 0 1 1 20 11.5Z" /><path d="M8 11h.01M12 11h.01M16 11h.01" /></>,
    sparkles: <><path d="m12 3 1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3Z" /><path d="m19 15 .9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9L19 15Z" /></>,
    orders: <><path d="M6 3.5h12v17l-2.5-1.7L13 20.5l-3-1.7-4 1.7v-17Z" /><path d="M9 8h6M9 12h6M9 16h3" /></>,
    group: <><circle cx="9" cy="8" r="3" /><path d="M3.5 20v-1.5A5.5 5.5 0 0 1 9 13h.5a5.5 5.5 0 0 1 5.5 5.5V20H3.5Z" /><path d="M16 5.5a3 3 0 0 1 0 5.8M18 14a5 5 0 0 1 2.5 4.5V20" /></>,
  };
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {paths[name]}
    </svg>
  );
}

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
  onShowSuggestions,
  onDeleteThread,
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
    } else if (id === "suggestions") {
      onShowSuggestions();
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
          <span className="sidebar-icon"><SidebarIcon name="chat" /></span>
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
                <li className="sidebar-history-row" key={conv.thread_id}>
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
                  <button
                    type="button"
                    className="sidebar-history-delete"
                    aria-label={`Delete conversation: ${conv.title}`}
                    title="Delete conversation"
                    onClick={() => onDeleteThread?.(conv)}
                  >
                    <svg
                      width="16"
                      height="16"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.8"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      aria-hidden="true"
                    >
                      <path d="M4 7h16M10 11v6M14 11v6M6 7l1 14h10l1-14M9 7V4h6v3" />
                    </svg>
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
          const isCurrent = item.id === "suggestions"
            ? activeView === "chat" && !activeThreadId
            : item.id === activeView;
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
                  {item.id === "signout" ? <SignOutIcon /> : <SidebarIcon name={item.icon} />}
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
