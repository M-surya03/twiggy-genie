import { useEffect, useState } from "react";
import Dropdown from "./Dropdown";
import { useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useSession } from "../state/session";

const cities = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Pune", "Chennai"];

export default function TopBar({ onMenu, menuRef }) {
  const { signOut, user, updateUser } = useSession();
  const [city, setCity] = useState(user?.city || "Bengaluru");
  const [diet, setDiet] = useState(user?.diet || "veg");
  const [accountOpen, setAccountOpen] = useState(false);
  const [preferenceError, setPreferenceError] = useState("");
  const navigate = useNavigate();
  const email = typeof user?.email === "string" ? user.email : "";
  const cityValue = cities.find((item) => item.toLowerCase() === city.toLowerCase()) || city;
  const cityOptions = cityValue && !cities.includes(cityValue)
    ? [...cities, cityValue]
    : cities;
  const dietLabels = { veg: "Veg", nonveg: "Non-veg", jain: "Jain", eggetarian: "Eggetarian" };
  const dietOptions = Object.keys(dietLabels);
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

  useEffect(() => {
    setCity(user?.city || "Bengaluru");
    setDiet(user?.diet || "veg");
  }, [user?.city, user?.diet]);

  const savePreference = async (field, value) => {
    const previousValue = field === "city" ? city : diet;
    setPreferenceError("");
    if (field === "city") setCity(value);
    else setDiet(value);
    try {
      const updatedProfile = await api("/auth/profile", {
        method: "PATCH",
        body: JSON.stringify({ [field]: value }),
      });
      updateUser(updatedProfile);
    } catch (error) {
      if (field === "city") setCity(previousValue);
      else setDiet(previousValue);
      setPreferenceError(error.message);
    }
  };

  return (
    <header className="topbar">
      <div className="topbar__left">
        <button ref={menuRef} type="button" className="icon-button topbar__menu" onClick={onMenu} aria-label="Open navigation">☰</button>
        <div className="topbar__status"><span /> Online</div>
      </div>
      <div className="topbar__actions">
        <Dropdown label="Location" value={cityValue} options={cityOptions} onChange={(value) => savePreference("city", value)} />
        <Dropdown
          label="Diet"
          value={dietLabels[diet] ? diet : "veg"}
          options={dietOptions}
          onChange={(value) => savePreference("diet", value)}
          formatOption={(value) => dietLabels[value] || value}
        />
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
        {preferenceError && <p className="topbar__preference-error" role="alert">{preferenceError}</p>}
      </div>
    </header>
  );
}
