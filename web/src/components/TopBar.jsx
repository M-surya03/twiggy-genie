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
  const { signOut } = useSession();
  const handleSignOut = async () => {
    try { await api("/auth/logout", { method: "POST" }); } catch {}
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
            <span className="account__avatar">AM</span>
            <span className="account__chevron" aria-hidden="true">⌄</span>
          </button>
          {accountOpen && (
            <div className="account__menu" role="menu">
              <button type="button" role="menuitem" onClick={() => setAccountOpen(false)}>Preferences</button>
              <button type="button" role="menuitem" onClick={() => setAccountOpen(false)}>Orders</button>
              <button type="button" role="menuitem" onClick={handleSignOut}>Sign out</button>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
