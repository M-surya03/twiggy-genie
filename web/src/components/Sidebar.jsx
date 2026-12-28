import { NavLink, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useSession } from "../state/session";

const nav = [
  { label: "Genie", to: "/", icon: "✦" },
  { label: "Explore", to: "/explore", icon: "⌕" },
  { label: "My orders", to: "/orders", icon: "▤" },
  { label: "Group", to: "/group", icon: "○○" },
  { label: "Preferences", to: "/preferences", icon: "≡" },
];

export default function Sidebar({ collapsed, drawerOpen, onCollapse, onClose, closeRef }) {
  const navigate = useNavigate();
  const { signOut, user } = useSession();
  const email = typeof user?.email === "string" ? user.email : "";
  const localName = email ? email.split("@")[0].replace(/[._-]+/g," ") : "";
  const displayName = localName
    ? localName.split(" ").filter(Boolean).map((part) => part.charAt(0).toUpperCase() + part.slice(1)).join(" ")
    : "User";
  const initials = displayName.split(" ").map((part) => part.charAt(0)).join("").slice(0,2).toUpperCase();
  const handleSignOut = async () => {
    void api("/auth/logout", { method: "POST" }).catch(() => {});
    signOut();
    navigate("/sign-in", { replace: true });
  };
  return (
    <>
      {drawerOpen && <button className="drawer-scrim" aria-label="Close navigation" onClick={onClose} />}
      <aside className={`sidebar ${collapsed ? "is-collapsed" : ""} ${drawerOpen ? "is-open" : ""}`} aria-label="Primary navigation">
        <div className="sidebar__head">
          <NavLink to="/" className="brand" aria-label="Twiggy home">
            <span className="brand__mark" aria-hidden="true">T</span>
            <span className="brand__name">twiggy</span>
          </NavLink>
          <button ref={closeRef} type="button" className="icon-button sidebar__close" onClick={onClose} aria-label="Close navigation">×</button>
        </div>

        <button type="button" className="new-chat">
          <span aria-hidden="true">＋</span>
          <span className="new-chat__label">New conversation</span>
        </button>

        <nav className="sidebar__nav" aria-label="App">
          <p className="sidebar__heading">Discover</p>
          {nav.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/"}
              className={({ isActive }) => `sidebar__item ${isActive ? "is-active" : ""}`}
              onClick={onClose}
              title={collapsed ? item.label : undefined}
            >
              <span className="sidebar__icon" aria-hidden="true">{item.icon}</span>
              <span className="sidebar__label">{item.label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="sidebar__recent">
          <p className="sidebar__heading">Recent</p>
          <button type="button" className="recent-thread">
            <span>Spicy dinner ideas</span>
            <small>Today</small>
          </button>
        </div>

        <div className="sidebar__footer">
          <button type="button" className="profile-chip" onClick={handleSignOut} aria-label="Sign out">
            <span className="profile-chip__avatar">{initials}</span>
            <span className="profile-chip__text"><strong>{displayName}</strong><small>{email || "Signed in"}</small></span>
            <span aria-hidden="true">Sign out</span>
          </button>
        </div>

        <button type="button" className="sidebar__collapse" onClick={onCollapse} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
          {collapsed ? "→" : "←"}
        </button>
      </aside>
    </>
  );
}
