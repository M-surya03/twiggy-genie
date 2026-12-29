import { useCallback, useEffect, useRef, useState } from "react";
import { Outlet, useNavigate } from "react-router-dom";
import Sidebar from "./Sidebar";
import TopBar from "./TopBar";
import { api } from "../lib/api";
import { useSession } from "../state/session";

function createThreadId() {
  return globalThis.crypto?.randomUUID?.().replaceAll("-", "") || `thread-${Date.now()}`;
}

function groupThreads(messages) {
  const threads = new Map();
  for (const message of messages) {
    const thread = threads.get(message.thread_id) || {
      id: message.thread_id,
      title: "",
      updatedAt: message.created_at,
    };
    if (!thread.title && message.role === "user") {
      thread.title = message.content;
    }
    if (new Date(message.created_at) > new Date(thread.updatedAt)) {
      thread.updatedAt = message.created_at;
    }
    threads.set(message.thread_id, thread);
  }
  return [...threads.values()]
    .map((thread) => ({ ...thread, title: thread.title || "Conversation" }))
    .sort((left, right) => new Date(right.updatedAt) - new Date(left.updatedAt))
    .slice(0, 8);
}

export default function AppShell() {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("twiggy-sidebar-collapsed") === "true");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [activeThreadId, setActiveThreadId] = useState(null);
  const [recentThreads, setRecentThreads] = useState([]);
  const [historyError, setHistoryError] = useState("");
  const [conversationNotice, setConversationNotice] = useState("");
  const menuButton = useRef(null);
  const drawerCloseButton = useRef(null);
  const navigate = useNavigate();
  const { token, user } = useSession();
  const userKey = user?.id || user?.email || "user";
  const activeThreadStorageKey = `twiggy-active-thread-${userKey}`;

  const refreshThreads = useCallback(async () => {
    try {
      const history = await api("/voice/history");
      setRecentThreads(groupThreads(history));
      setHistoryError("");
    } catch (error) {
      setHistoryError(error.message);
    }
  }, []);

  useEffect(() => {
    if (!token) return undefined;
    let threadId = localStorage.getItem(activeThreadStorageKey);
    if (!threadId) {
      threadId = createThreadId();
      localStorage.setItem(activeThreadStorageKey, threadId);
    }
    setActiveThreadId(threadId);
    void refreshThreads();
    return undefined;
  }, [activeThreadStorageKey, refreshThreads, token]);

  useEffect(() => {
    const onHistoryUpdated = () => void refreshThreads();
    window.addEventListener("twiggy:history-updated", onHistoryUpdated);
    return () => window.removeEventListener("twiggy:history-updated", onHistoryUpdated);
  }, [refreshThreads]);

  useEffect(() => {
    localStorage.setItem("twiggy-sidebar-collapsed", String(collapsed));
  }, [collapsed]);

  useEffect(() => {
    if (drawerOpen) requestAnimationFrame(() => drawerCloseButton.current?.focus());
  }, [drawerOpen]);

  useEffect(() => {
    const onKeyDown = (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "b") {
        event.preventDefault();
        if (window.innerWidth >= 1024) setCollapsed((value) => !value);
      }
      if (event.key === "Escape" && drawerOpen) closeDrawer();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  const closeDrawer = () => {
    setDrawerOpen(false);
    requestAnimationFrame(() => menuButton.current?.focus());
  };

  const selectThread = (threadId) => {
    localStorage.setItem(activeThreadStorageKey, threadId);
    setActiveThreadId(threadId);
    setDrawerOpen(false);
    navigate("/");
  };

  const startConversation = () => {
    const threadId = createThreadId();
    localStorage.setItem(activeThreadStorageKey, threadId);
    setActiveThreadId(threadId);
    setDrawerOpen(false);
    navigate("/");
  };

  const deleteConversation = async (threadId) => {
    const confirmed = window.confirm("Delete this conversation history?");
    if (!confirmed) return;
    try {
      await api(`/voice/history?thread_id=${encodeURIComponent(threadId)}`, { method: "DELETE" });
      if (threadId === activeThreadId) {
        const nextThreadId = createThreadId();
        localStorage.setItem(activeThreadStorageKey, nextThreadId);
        setActiveThreadId(nextThreadId);
        navigate("/");
      }
      setConversationNotice("Conversation deleted.");
      await refreshThreads();
    } catch (error) {
      setConversationNotice(error.message);
    }
  };

  const shareConversation = async (threadId) => {
    try {
      const response = await api(`/voice/history/${encodeURIComponent(threadId)}/share`, { method: "POST" });
      const link = `${window.location.origin}/conversations/shared/${response.share_code}`;
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(link);
      } else {
        const input = document.createElement("input");
        input.value = link;
        document.body.append(input);
        input.select();
        document.execCommand("copy");
        input.remove();
      }
      setConversationNotice("Conversation link copied.");
    } catch (error) {
      setConversationNotice(error.message);
    }
  };

  return (
    <div className={`app-shell ${collapsed ? "is-collapsed" : ""}`}>
      <Sidebar
        collapsed={collapsed}
        drawerOpen={drawerOpen}
        onCollapse={() => setCollapsed((value) => !value)}
        onClose={() => drawerOpen && closeDrawer()}
        onNewConversation={startConversation}
        recentThreads={recentThreads}
        activeThreadId={activeThreadId}
        historyError={historyError}
        conversationNotice={conversationNotice}
        onSelectThread={selectThread}
        onDeleteConversation={deleteConversation}
        onShareConversation={shareConversation}
        closeRef={drawerCloseButton}
      />
      <div className="app-shell__body">
        <TopBar menuRef={menuButton} onMenu={() => setDrawerOpen(true)} />
        <Outlet context={{
          activeThreadId,
          historyError,
          refreshThreads,
        }} />
      </div>
    </div>
  );
}
