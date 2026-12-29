import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../lib/api";

export default function SharedConversation() {
  const { shareCode } = useParams();
  const [messages, setMessages] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    api(`/voice/shared/${encodeURIComponent(shareCode)}`)
      .then(setMessages)
      .catch((requestError) => setError(requestError.message));
  }, [shareCode]);

  return (
    <main className="page shared-conversation">
      <p className="page__eyebrow">Shared conversation</p>
      <h1>Conversation history</h1>
      {error && <p role="alert">{error}</p>}
      {!error && messages.length === 0 && <p>Loading shared conversation…</p>}
      {messages.length > 0 && (
        <div className="shared-conversation__messages" role="log">
          {messages.map((message) => (
            <div className={`shared-conversation__message shared-conversation__message--${message.role}`} key={message.id}>
              <small>{message.role === "user" ? "You" : "Genie"}</small>
              <p>{message.content}</p>
            </div>
          ))}
        </div>
      )}
    </main>
  );
}
