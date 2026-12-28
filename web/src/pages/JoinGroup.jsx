import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../lib/api";

export default function JoinGroup() {
  const { shareCode } = useParams();
  const [group, setGroup] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api(`/groups/shared/${shareCode}`)
      .then(setGroup)
      .catch((requestError) => setError(requestError.message));
  }, [shareCode]);

  return (
    <main className="page join-group">
      <p className="page__eyebrow">Shared group</p>
      {error && <p role="alert">{error}</p>}
      {!error && !group && <p>Loading group…</p>}
      {group && (
        <>
          <h1>{group.name}</h1>
          <p>{group.status} · {group.city}</p>
          <p>Sign in to add items to this group.</p>
        </>
      )}
    </main>
  );
}
