import { useState } from "react";
import { api } from "../lib/api";

export default function Group() {
  const [name, setName] = useState("");
  const [city, setCity] = useState("");
  const [group, setGroup] = useState(null);
  const [error, setError] = useState("");

  const create = async (event) => {
    event.preventDefault();
    setError("");
    try { setGroup(await api("/groups", { method:"POST", body:JSON.stringify({ name, city:city || null }) })); }
    catch (requestError) { setError(requestError.message); }
  };

  return (
    <main className="page group-page">
      <p className="page__eyebrow">Group ordering</p><h1>Plan together</h1>
      {error && <p role="alert">{error}</p>}
      {!group ? (
        <form onSubmit={create}>
          <label>Group name<input value={name} onChange={(event)=>setName(event.target.value)} required /></label>
          <label>City<input value={city} onChange={(event)=>setCity(event.target.value)} /></label>
          <button type="submit">Create group</button>
        </form>
      ) : (
        <section>
          <h2>{group.name}</h2>
          <p>Status: {group.status}</p>
          <label>Share link<input readOnly value={`${window.location.origin}/groups/shared/${group.share_code}`} /></label>
          <p>Share code: {group.share_code}</p>
        </section>
      )}
    </main>
  );
}
