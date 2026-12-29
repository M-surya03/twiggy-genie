import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useSession } from "../state/session";

export default function Preferences() {
  const { updateUser } = useSession();
  const [profile, setProfile] = useState(null);
  const [addresses, setAddresses] = useState([]);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");

  useEffect(() => {
    Promise.all([api("/auth/profile"), api("/auth/addresses")])
      .then(([nextProfile, nextAddresses]) => { setProfile(nextProfile); setAddresses(nextAddresses); })
      .catch((requestError) => setError(requestError.message));
  }, []);

  const save = async (event) => {
    event.preventDefault();
    setSaved("");
    setError("");
    try {
      const updatedProfile = await api("/auth/profile", { method: "PATCH", body: JSON.stringify({
        diet: profile.diet,
        allergens: profile.allergens,
        budget: profile.budget || null,
        address: profile.address || null,
        city: profile.city || null,
      }) });
      setProfile(updatedProfile);
      updateUser(updatedProfile);
      setSaved("Saved");
    } catch (requestError) { setError(requestError.message); }
  };

  if (!profile) return <main className="page"><p>Loading preferences…</p>{error && <p role="alert">{error}</p>}</main>;

  return (
    <main className="page preferences-page">
      <p className="page__eyebrow">Preferences</p><h1>Your preferences</h1>
      {error && <p role="alert">{error}</p>} {saved && <p role="status">{saved}</p>}
      <form onSubmit={save}>
        <label>Diet<select value={profile.diet || ""} onChange={(event) => setProfile({...profile,diet:event.target.value})}><option value="veg">Veg</option><option value="nonveg">Non-veg</option><option value="jain">Jain</option><option value="eggetarian">Eggetarian</option></select></label>
        <label>Allergens (comma-separated)<input value={(profile.allergens || []).join(", ")} onChange={(event) => setProfile({...profile, allergens:event.target.value.split(",").map((value)=>value.trim()).filter(Boolean)})} /></label>
        <label>City<input value={profile.city || ""} onChange={(event) => setProfile({...profile,city:event.target.value})} /></label>
        <label>Budget<input type="number" min="1" step="1" value={profile.budget ?? ""} onChange={(event) => setProfile({...profile,budget:event.target.value ? Number(event.target.value) : null})} /></label>
        <label>Delivery address<input value={profile.address || ""} onChange={(event) => setProfile({...profile,address:event.target.value})} /></label>
        <button type="submit">Save</button>
      </form>
      <section><h2>Saved addresses</h2>{addresses.map((address) => <p key={address.id}>{address.label}: {address.address}{address.is_default ? " (default)" : ""}</p>)}</section>
    </main>
  );
}
