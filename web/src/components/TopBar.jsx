import { useState } from "react";
import Dropdown from "./Dropdown";
import { useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useSession } from "../state/session";

const cities = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Pune", "Chennai"];
const diets = ["Veg", "Non-veg", "Jain", "Eggetarian"];

export default function TopBar({ onMenu, menuRef }) {
  const [city, setCity] = useState("Bengaluru");
  const [diet, setDiet] = useState("Veg");
  const [accountOpen, setAccountOpen] = useState(false);
  const navigate = useNavigate();
  const { signOut, user } = useSession();
  const email = typeof user?.email === "string" ? user.email : "";
  const localName = email ? email.split("@")[0].replace(/[._-]+/g," ") : "";
  const displayName = localName
    ? localName.split(" ").filter(Boolean).map((part) => part.charAt(0).toUpperCase() + part.slice(1)).join(" ")
    : "User";
  const initials = displayName.split(" ").map((part) => part.charAt(0)).join("").slice(0,2).toUpperCase();
  const goTo = (path) => {
    setAccountOpen(false);
    navigate(path);
  };
  const handleSignOut = async () => {
    void api("/auth/logout", { method: "POST" }).catch(() => {});
    signOut();
    navigate("/sign-in", { replace: true });
  };

  return (
    <header className="topbar">
      <div className="topbar__left">
        <button ref={menuRef} type="button" className="icon-button topbar__menu" onClick={onMenu} aria-label="Open navigation">☰</button>
        <div className="topbar__status"><span /> Online</div>
      </div>
      <div className="topbar__actions">
        <Dropdown label="Location" value={city} options={cities} onChange={setCity} />
        <Dropdown label="Diet" value={diet} options={diets} onChange={setDiet} />
        <div className="account">
          <button type="button" className="account__trigger" aria-haspopup="menu" aria-expanded={accountOpen} onClick={() => setAccountOpen((value) => !value)}>
            <span className="account__avatar" title={displayName}>{initials}</span>
            <span className="account__chevron" aria-hidden="true">⌄</span>
          </button>
          {accountOpen && (
            <div className="account__menu" role="menu">
              <button type="button" role="menuitem" onClick={() => goTo("/preferences")}>Preferences</button>
              <button type="button" role="menuitem" onClick={() => goTo("/orders")}>Orders</button>
              <button type="button" role="menuitem" onClick={handleSignOut}>Sign out</button>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
