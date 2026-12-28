import { useEffect, useRef, useState } from "react";
import {
  Beef,
  CakeSlice,
  ClipboardList,
  Coffee,
  CookingPot,
  CupSoda,
  Fish,
  IceCreamBowl,
  LogOut,
  MessageSquarePlus,
  MoreHorizontal,
  Pizza,
  Salad,
  Sandwich,
  Search,
  Soup,
  Sparkles,
  Utensils,
  Users,
  X,
} from "lucide-react";
import {
  CHAT_ICON_OPTIONS,
  DEFAULT_CHAT_ICON,
} from "./chatIcons.js";

const BOTTOM_NAV_ITEMS = [
  { id: "suggestions", label: "Suggestions", Icon: Sparkles, ariaLabel: "Suggestions" },
  { id: "orders", label: "Orders", Icon: ClipboardList, ariaLabel: "Orders" },
  { id: "group", label: "Group", Icon: Users, ariaLabel: "Group" },
  { id: "signout", label: "Sign out", Icon: LogOut, ariaLabel: "Sign out" },
];

const CHAT_ICON_COMPONENTS = {
  utensils: Utensils,
  soup: Soup,
  pizza: Pizza,
  sandwich: Sandwich,
  salad: Salad,
  beef: Beef,
  fish: Fish,
  "cooking-pot": CookingPot,
  coffee: Coffee,
  cake: CakeSlice,
  "ice-cream": IceCreamBowl,
  "cup-soda": CupSoda,
};

function ChatIcon({ name, size = 18 }) {
  const Icon = CHAT_ICON_COMPONENTS[name] ?? Utensils;
  return <Icon size={size} strokeWidth={1.8} aria-hidden="true" />;
}

export default function Sidebar({
  activeView,
  open,
  collapsed,
  conversations,
  activeThreadId,
  currentThreadId,
  chatIcons,
  onClose,
  onNewChat,
  onChooseChatIcon,
  onSelectThread,
  onNavigate,
  onShowSuggestions,
  onDeleteThread,
  onShareThread,
  onSignOut,
}) {
  const [searchQuery, setSearchQuery] = useState("");
  const [openMenuThreadId, setOpenMenuThreadId] = useState(null);
  const [iconPickerOpen, setIconPickerOpen] = useState(false);
  const sidebarRef = useRef(null);
  const closeButtonRef = useRef(null);
  const onCloseRef = useRef(onClose);

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    const mobile = window.matchMedia("(max-width: 767px)").matches;
    if (!mobile) {
      return undefined;
    }

    requestAnimationFrame(() => closeButtonRef.current?.focus());
    const onKeyDown = (event) => {
      if (event.key === "Escape") {
        onCloseRef.current();
        return;
      }
      if (event.key !== "Tab") {
        return;
      }
      const focusable = sidebarRef.current?.querySelectorAll(
        'a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])',
      );
      if (!focusable?.length) {
        event.preventDefault();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const focusIsOutside = !sidebarRef.current?.contains(document.activeElement);
      if (event.shiftKey && (document.activeElement === first || focusIsOutside)) {
        event.preventDefault();
        last.focus();
      } else if (
        !event.shiftKey &&
        (document.activeElement === last || focusIsOutside)
      ) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open]);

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
      id="main-sidebar"
      ref={sidebarRef}
      className={`sidebar${open ? " sidebar-open" : ""}${collapsed ? " sidebar-is-collapsed" : ""}`}
      aria-label="Main navigation"
    >
      <div className="sidebar-mobile-header">
        <span className="sidebar-brand">Twiggy</span>
        <button
          type="button"
          className="sidebar-close-btn"
          ref={closeButtonRef}
          onClick={onClose}
          aria-label="Close menu"
        >
          <X size={18} strokeWidth={1.8} aria-hidden="true" />
          <span>Close</span>
        </button>
      </div>

      {/* Top: New chat */}
      <div className="sidebar-top">
        <div className="sidebar-new-chat-row">
          <div className="sidebar-new-chat-icon-wrap">
            <button
              type="button"
              className="sidebar-new-chat-icon"
              aria-label="Choose icon for this chat"
              aria-expanded={iconPickerOpen}
              aria-haspopup="true"
              title="Choose chat icon"
              onClick={() => setIconPickerOpen((current) => !current)}
            >
              <ChatIcon name={chatIcons?.[currentThreadId] ?? DEFAULT_CHAT_ICON} size={20} />
            </button>
            {iconPickerOpen && (
              <div
                className="sidebar-icon-picker"
                role="group"
                aria-label="Choose a food-themed chat icon"
              >
                {CHAT_ICON_OPTIONS.map((emoji) => (
                  <button
                    type="button"
                    key={emoji}
                    aria-label={`Use ${emoji} as this chat's icon`}
                    aria-pressed={chatIcons?.[currentThreadId] === emoji}
                    onClick={() => {
                      onChooseChatIcon?.(currentThreadId, emoji);
                      setIconPickerOpen(false);
                    }}
                  >
                    <ChatIcon name={emoji} size={18} />
                  </button>
                ))}
              </div>
            )}
          </div>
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
            <span className="sidebar-icon"><MessageSquarePlus size={18} strokeWidth={1.8} aria-hidden="true" /></span>
            <span className="sidebar-label">New chat</span>
          </button>
        </div>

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
          <Search size={16} strokeWidth={1.8} aria-hidden="true" />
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
                      setOpenMenuThreadId(null);
                      onClose();
                    }}
                  >
                    <span className="sidebar-history-icon" aria-hidden="true">
                      <ChatIcon name={conv.icon ?? chatIcons?.[conv.thread_id] ?? DEFAULT_CHAT_ICON} />
                    </span>
                    <span className="sidebar-label">{conv.title}</span>
                  </button>
                  <div className="sidebar-history-actions">
                    <button
                      type="button"
                      className="sidebar-history-menu-toggle"
                      aria-label={`Options for conversation: ${conv.title}`}
                      aria-expanded={openMenuThreadId === conv.thread_id}
                      aria-haspopup="menu"
                      title="Conversation options"
                      onClick={() =>
                        setOpenMenuThreadId((current) =>
                          current === conv.thread_id ? null : conv.thread_id,
                        )
                      }
                    >
                      <MoreHorizontal size={18} strokeWidth={1.8} aria-hidden="true" />
                    </button>
                    {openMenuThreadId === conv.thread_id && (
                      <div className="sidebar-history-menu" role="menu">
                        <button
                          type="button"
                          role="menuitem"
                          onClick={() => {
                            onShareThread?.(conv);
                            setOpenMenuThreadId(null);
                          }}
                        >
                          Share link
                        </button>
                        <button
                          type="button"
                          role="menuitem"
                          onClick={() => {
                            onDeleteThread?.(conv);
                            setOpenMenuThreadId(null);
                          }}
                        >
                          Delete chat
                        </button>
                      </div>
                    )}
                  </div>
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
            ? activeView === "suggestions"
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
                  <item.Icon size={18} strokeWidth={1.8} aria-hidden="true" />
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
