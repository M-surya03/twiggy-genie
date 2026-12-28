import { useEffect, useState } from "react";
import { api } from "../lib/api";
import DishRow from "../components/DishRow";

export default function Explore() {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState([]);
  const [state, setState] = useState("idle");
  const [error, setError] = useState("");

  const search = async (nextQuery = query) => {
    setState("loading");
    setError("");
    try {
      const params = new URLSearchParams();
      if (nextQuery.trim()) params.set("query", nextQuery.trim());
      const data = await api(`/catalog/search${params.toString() ? `?${params}` : ""}`);
      setResults(Array.isArray(data) ? data : []);
      setState("success");
    } catch (requestError) {
      setError(requestError.message);
      setState("error");
    }
  };

  useEffect(() => { search(""); }, []);

  return (
    <main className="page explore-page">
      <p className="page__eyebrow">Discover</p>
      <h1>Explore</h1>
      <form className="explore-search" onSubmit={(event) => { event.preventDefault(); search(); }}>
        <label htmlFor="explore-query">Search dishes or restaurants</label>
        <div><input id="explore-query" value={query} onChange={(event) => setQuery(event.target.value)} /><button type="submit">Search</button></div>
      </form>
      {state === "loading" && <p>Loading dishes…</p>}
      {state === "error" && <p role="alert">{error}</p>}
      {state === "success" && results.length === 0 && <p>Nothing matches these filters.</p>}
      {results.map((result, index) => <DishRow key={result?.dish?.id || index} result={result} />)}
    </main>
  );
}
