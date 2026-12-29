import { useEffect, useRef, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { useSession } from "../state/session";
import { api } from "../lib/api";
import DishRow from "./DishRow";
import { useCart } from "../state/cart";
import Plate from "./Plate";
import { readSse } from "../lib/stream";

const starters = [
  "Find dinner ready in 30 minutes",
  "Show me vegetarian options",
];

export default function ChatWelcome() {
  const session = useSession();
  const { activeThreadId, historyError, refreshThreads } = useOutletContext() || {};
  const { cart } = useCart() || {};
  const [draft, setDraft] = useState("");
  const [messages, setMessages] = useState([]);
  const [listening, setListening] = useState(false);
  const [voiceSupported, setVoiceSupported] = useState(false);
  const [now, setNow] = useState(() => new Date());
  const [results, setResults] = useState([]);
  const [searchState, setSearchState] = useState("idle");
  const [searchError, setSearchError] = useState("");
  const [assistantText, setAssistantText] = useState("");
  const [toolEvents, setToolEvents] = useState([]);
  const [streaming, setStreaming] = useState(false);
  const recognitionRef = useRef(null);
  const voiceBaseRef = useRef("");
  const textareaRef = useRef(null);
  const stageRef = useRef(null);

  const resizeTextarea = (element) => {
    if (!element) return;
    element.style.height = "36px";
    const contentHeight = element.scrollHeight - 10;
    element.style.height = `${Math.min(Math.max(contentHeight, 36), 120)}px`;
  };

  useEffect(() => {
    if (!draft) resizeTextarea(textareaRef.current);
  }, [draft]);

  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 30_000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    if (!activeThreadId) return undefined;
    let cancelled = false;
    setMessages([]);
    setResults([]);
    setAssistantText("");
    setToolEvents([]);
    setSearchState("idle");
    setSearchError("");
    api(`/voice/history?thread_id=${encodeURIComponent(activeThreadId)}`)
      .then((history) => {
        if (!cancelled) {
          setMessages(history.map((message) => ({
            id: message.id,
            role: message.role,
            content: message.content,
          })));
        }
      })
      .catch((error) => {
        if (!cancelled) {
          setSearchError(error.message);
          setSearchState("error");
        }
      });
    return () => { cancelled = true; };
  }, [activeThreadId]);

  useEffect(() => {
    if (stageRef.current) stageRef.current.scrollTop = stageRef.current.scrollHeight;
  }, [messages, assistantText, streaming]);

  useEffect(() => {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    setVoiceSupported(Boolean(SpeechRecognition));
    if (!SpeechRecognition) return undefined;

    const recognition = new SpeechRecognition();
    recognition.continuous = false;
    recognition.interimResults = true;
    recognition.lang = "en-IN";
    recognition.onresult = (event) => {
      let transcript = "";
      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        transcript += event.results[index][0]?.transcript || "";
      }
      const base = voiceBaseRef.current;
      setDraft(`${base}${base && transcript && !/\s$/.test(base) ? " " : ""}${transcript}`);
    };
    recognition.onend = () => setListening(false);
    recognition.onerror = () => setListening(false);
    recognitionRef.current = recognition;
    return () => recognition.abort();
  }, []);

  const toggleVoice = () => {
    const recognition = recognitionRef.current;
    if (!recognition) return;
    if (listening) {
      recognition.stop();
      setListening(false);
      return;
    }
    try {
      voiceBaseRef.current = draft;
      recognition.start();
      setListening(true);
    } catch {
      setListening(false);
    }
  };

  const send = async () => {
    if (!draft.trim() || streaming || !activeThreadId) return;
    const query = draft.trim();
    setMessages((entries) => [...entries, {
      id: `local-${Date.now()}`,
      role: "user",
      content: query,
    }]);
    setDraft("");
    setSearchState("streaming");
    setSearchError("");
    setResults([]);
    setAssistantText("");
    setToolEvents([]);
    setStreaming(true);
    const baseUrl = import.meta.env.VITE_API_BASE_URL;
    if (!baseUrl) {
      setSearchError("Set VITE_API_BASE_URL in the frontend environment.");
      setSearchState("error");
      setStreaming(false);
      return;
    }
    try {
      const response = await fetch(`${baseUrl}/voice/chat/stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${session.token}` },
        body: JSON.stringify({ message: query, thread_id: activeThreadId }),
      });
      await readSse(response, (eventName, payload) => {
        const stripUntrustedTags = (text) => String(text || "").replace(/<\/?untrusted_restaurant_text>/gi, "");
        if (eventName === "token") setAssistantText((text) => text + stripUntrustedTags(payload.text));
        if (payload.type === "tool_call") setToolEvents((events) => [...events.filter((event) => event.call_id !== payload.call_id), payload]);
        if (payload.type === "cart") setAssistantText((text) => text);
        if (payload.type === "order") setAssistantText((text) => text);
        if (eventName === "done") {
          const answer = stripUntrustedTags(payload.message);
          setAssistantText("");
          if (answer) setMessages((entries) => [...entries, {
            id: `local-${Date.now()}-assistant`,
            role: "assistant",
            content: answer,
          }]);
          const options = Array.isArray(payload.last_options) ? payload.last_options : [];
          setResults(options.map((option) => ({
            dish: { id: option.dish_id, name: option.name_untrusted, veg_type: option.veg_type, price: option.price, spice_level: option.spice_level },
            restaurant: { id: option.restaurant_id, name: option.restaurant_name_untrusted },
            eta_minutes: option.eta_minutes,
          })));
          setSearchState("success");
          window.dispatchEvent(new Event("twiggy:history-updated"));
        }
        if (eventName === "error") {
          setSearchError(payload.message || "The assistant couldn't complete this request.");
          window.dispatchEvent(new Event("twiggy:history-updated"));
        }
      });
    } catch (error) {
      setSearchError(error.message);
      setSearchState("error");
    } finally {
      setStreaming(false);
      refreshThreads?.();
    }
  };

  const weekday = new Intl.DateTimeFormat(undefined, { weekday: "long" }).format(now);
  const date = new Intl.DateTimeFormat(undefined, { month: "long", day: "numeric", year: "numeric" }).format(now);
  const time = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" }).format(now);
  const hour = now.getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const profileName =
    session?.user?.name ||
    session?.user?.full_name ||
    (typeof session?.user?.email === "string" ? session.user.email.split("@")[0] : "");
  const displayName = profileName
    ? profileName.charAt(0).toUpperCase() + profileName.slice(1)
    : "Alex";

  return (
    <main className="chat-page">
      <section className="chat-stage" ref={stageRef}>
        <div className="chat-stage__heading">
          <p className="chat-stage__datetime">{weekday} · {date} · {time}</p>
          <h1>{greeting}, {displayName}.</h1>
        </div>
        {historyError && <p className="chat-search-status" role="status">{historyError}</p>}
        {searchState === "error" && messages.length === 0 && (
          <p className="chat-search-status" role="alert">{searchError}</p>
        )}

        {messages.length === 0 && !streaming && (
          <div className="conversation-empty">
            <div className="conversation-empty__mark" aria-hidden="true">T</div>
            <p>Where should we begin?</p>
            <div className="suggestion-pills" aria-label="Starter prompts">
              {starters.map((starter) => (
                <button type="button" key={starter} onClick={() => setDraft(starter)}>{starter}</button>
              ))}
            </div>
          </div>
        )}

        {(messages.length > 0 || streaming) && (
          <div className="conversation-thread" role="log" aria-live="polite">
            {messages.map((message) => (
              <div
                className={`conversation-message conversation-message--${message.role === "user" ? "user" : "assistant"}`}
                key={message.id}
              >
                <p>{message.content}</p>
              </div>
            ))}
            {streaming && <p className="chat-search-status">Genie is working…</p>}
            {toolEvents.length > 0 && (
              <div className="chat-tool-live" aria-live="polite">
                {toolEvents.map((event) => (
                  <p key={event.call_id}>MCP · {event.name} · {event.status}</p>
                ))}
              </div>
            )}
            {toolEvents.length > 0 && (
              <details className="chat-tools" open>
                <summary>MCP activity ({toolEvents.length})</summary>
                {toolEvents.map((event) => (
                  <p key={event.call_id}><strong>{event.name}</strong> · {event.status}{event.code ? ` · ${event.code}` : ""}</p>
                ))}
              </details>
            )}
            {searchState === "error" && <p className="chat-search-status" role="alert">{searchError}</p>}
            {assistantText && <p className="chat-answer">{assistantText}</p>}
            {searchState === "success" &&
              results.length === 0 &&
              toolEvents.some((event) => event.name === "search_restaurants") &&
              <p className="chat-search-status">No dishes matched that search.</p>}
            {results.length > 0 && (
              <div className="chat-results" aria-label="Dish results">
                {results.slice(0, 6).map((result, index) => (
                  <DishRow key={result?.dish?.id || index} result={result} />
                ))}
              </div>
            )}
          </div>
        )}
      </section>

      <aside className="chat-aside" aria-label="Today's context">
        {cart?.items?.length > 0 ? <Plate cart={cart} /> : (
        <div className="context-card">
          <div className="context-card__top">
            <span>For tonight</span>
            <button type="button" aria-label="More options">•••</button>
          </div>
          <div className="context-card__plate" aria-hidden="true">
            <span className="context-card__ring" />
            <span className="context-card__leaf">⌁</span>
          </div>
          <h3>Dinner inspiration</h3>
          <p>Based on your saved food and location preferences.</p>
          <button type="button" className="context-card__action">Explore nearby <span>→</span></button>
        </div>
        )}
        <div className="mini-status">
          <span className="mini-status__dot" />
          <div><strong>Genie is ready</strong><small>Personalised suggestions enabled</small></div>
        </div>
      </aside>

      <form
        className="composer"
        onSubmit={(event) => {
          event.preventDefault();
          send();
        }}
      >
        <label htmlFor="chat-draft">Ask Genie anything</label>
        <div className="composer__box">
          <textarea
            ref={textareaRef}
            id="chat-draft"
            rows={1}
            value={draft}
            onChange={(event) => {
              setDraft(event.target.value);
              resizeTextarea(event.target);
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                send();
              }
            }}
            placeholder="Ask Genie anything..."
            aria-label="Message Genie"
          />
          <div className="composer__tools">
            <button type="button" aria-label="Attach">＋</button>
            {voiceSupported && (
              <button
                type="button"
                className={`composer__voice ${listening ? "is-listening" : ""}`}
                onClick={toggleVoice}
                aria-label={listening ? "Stop voice input" : "Start voice input"}
                title={listening ? "Stop voice input" : "Voice input"}
              >
                <svg viewBox="0 0 24 24" aria-hidden="true">
                  <rect x="9" y="3" width="6" height="11" rx="3" />
                  <path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3M8.5 21h7" />
                </svg>
              </button>
            )}
            <button type="submit" disabled={!draft.trim() || streaming || !activeThreadId} aria-label="Send message">↑</button>
          </div>
        </div>
        <p>Genie can make mistakes. Check restaurant details before ordering.</p>
      </form>
    </main>
  );
}
