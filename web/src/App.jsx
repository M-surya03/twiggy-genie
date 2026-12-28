import { useEffect, useRef, useState } from "react";
import {
  Clock3,
  Compass,
  Flame,
  Menu,
  Mic,
  Send,
  SlidersHorizontal,
  Square,
  Utensils,
} from "lucide-react";

import { apiRequest, streamGetRequest, streamRequest } from "./lib/api.ts";
import DishDetailSheet from "./components/DishDetailSheet.jsx";
import CatalogFilterBar from "./components/CatalogFilterBar.jsx";
import FoodCategoryGrid from "./components/FoodCategoryGrid.jsx";
import OrdersPage from "./components/OrdersPage.jsx";
import PlatePanel from "./components/PlatePanel.jsx";
import ReviewOrderSheet from "./components/ReviewOrderSheet.jsx";
import SettingsDrawer from "./components/SettingsDrawer.jsx";
import SharedGroupPage from "./components/SharedGroupPage.jsx";
import Sidebar from "./components/Sidebar.jsx";
import SuggestionsPage from "./components/SuggestionsPage.jsx";
import SuggestionRow from "./components/SuggestionRow.jsx";
import ToolActivityLine from "./components/ToolActivityLine.jsx";
import TrackingBar from "./components/TrackingBar.jsx";
import {
  EMPTY_CATALOG_FILTERS,
  activeCatalogFilters,
  buildCatalogSearchParams,
  catalogCuisineOptions,
  resetCatalogSearch,
  toggleCatalogFilter,
} from "./components/catalogFilters.js";
import { buildProfileChanges } from "./components/profilePreferences.js";
import {
  getUiStorage,
  persistUiState,
  readUiState,
} from "./components/uiState.js";
import {
  DEFAULT_CHAT_ICON,
  persistChatIconMap,
  readChatIconMap,
  setThreadChatIcon,
} from "./components/chatIcons.js";
import {
  dedupeClarifyingMessages,
  displayMessage,
  friendlyError,
  limitSentences,
  normalizeSuggestion,
  plateCount,
  preferenceSummary,
} from "./components/utils.js";
import "./styles.css";

const EMPTY_CART = { id: null, restaurant_id: null, items: [], total: 0 };
const EMPTY_PROFILE = {
  email: "",
  city: "",
  diet: "veg",
  allergens: [],
  budget: null,
  address: "",
};
const SUPPORTED_SUGGESTION_CITIES = [
  "Bengaluru",
  "Mumbai",
  "Delhi",
  "Hyderabad",
  "Chennai",
  "Pune",
];

function profileDraftFrom(profile) {
  return {
    city: profile.city ?? "",
    diet: profile.diet ?? "veg",
    allergens: (profile.allergens ?? []).join(", "),
    budget: profile.budget == null ? "" : String(profile.budget),
    address: profile.address ?? "",
  };
}

function errorText(error) {
  return error instanceof Error ? error.message : "Something went wrong.";
}

function ComposerIcon({ name }) {
  const icons = {
    microphone: Mic,
    stop: Square,
    send: Send,
  };
  const Icon = icons[name] ?? Send;
  return <Icon size={20} strokeWidth={1.8} aria-hidden="true" />;
}

function readRoute() {
  if (typeof window === "undefined") {
    return { view: "chat", groupCode: null };
  }
  const path = window.location.pathname;
  const groupMatch = path.match(/^\/group\/([^/]+)\/?$/);
  if (groupMatch) {
    return { view: "group", groupCode: decodeURIComponent(groupMatch[1]) };
  }
  const queryGroup = new URLSearchParams(window.location.search).get("group");
  if (queryGroup) {
    return { view: "group", groupCode: queryGroup };
  }
  if (path === "/orders") {
    return { view: "orders", groupCode: null };
  }
  if (path === "/suggestions") {
    return { view: "suggestions", groupCode: null };
  }
  if (path === "/group") {
    return { view: "group", groupCode: null };
  }
  return { view: "chat", groupCode: null };
}

function App() {
  const [route, setRoute] = useState(readRoute);
  const [token, setToken] = useState(null);
  const [authMode, setAuthMode] = useState("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [profile, setProfile] = useState(EMPTY_PROFILE);
  const [profileDraft, setProfileDraft] = useState(profileDraftFrom(EMPTY_PROFILE));
  const [addresses, setAddresses] = useState([]);
  const [addressNotice, setAddressNotice] = useState("");
  const [profileSaveNotice, setProfileSaveNotice] = useState(null);
  const [cart, setCart] = useState(EMPTY_CART);
  const [messages, setMessages] = useState([]);
  const [message, setMessage] = useState("");
  const [streamingText, setStreamingText] = useState("");
  const [toolCalls, setToolCalls] = useState([]);
  const [lastOptions, setLastOptions] = useState([]);
  const [contextualSuggestions, setContextualSuggestions] = useState([]);
  const [suggestionContext, setSuggestionContext] = useState(null);
  const [suggestionsLoading, setSuggestionsLoading] = useState(false);
  const [suggestionsError, setSuggestionsError] = useState("");
  const [catalogQuery, setCatalogQuery] = useState("");
  const [catalogFilters, setCatalogFilters] = useState(() => ({
    ...EMPTY_CATALOG_FILTERS,
  }));
  const [catalogOptions, setCatalogOptions] = useState([]);
  const [catalogCuisineChoices, setCatalogCuisineChoices] = useState([]);
  const [catalogLoading, setCatalogLoading] = useState(false);
  const [catalogError, setCatalogError] = useState("");
  const [catalogCoordinates, setCatalogCoordinates] = useState(null);
  const [pendingConfirmation, setPendingConfirmation] = useState(null);
  const [recentOrder, setRecentOrder] = useState(null);
  const [orderUpdates, setOrderUpdates] = useState([]);
  const [trackingState, setTrackingState] = useState("idle");
  const [orderHistory, setOrderHistory] = useState([]);
  const [chatHistoryRows, setChatHistoryRows] = useState([]);
  const [chatIcons, setChatIcons] = useState(() =>
    readChatIconMap(getUiStorage()),
  );
  const [activeThreadId, setActiveThreadId] = useState(null);
  const [newOrderDialogOpen, setNewOrderDialogOpen] = useState(false);
  const [newOrderError, setNewOrderError] = useState("");
  const [pendingConversationDelete, setPendingConversationDelete] = useState(null);
  const [activeGroup, setActiveGroup] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [lastRequest, setLastRequest] = useState(null);
  const [busy, setBusy] = useState(false);
  const [plateExpanded, setPlateExpanded] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [uiState, setUiState] = useState(() =>
    readUiState(
      getUiStorage(),
      typeof window !== "undefined" ? window.innerWidth : 1024,
    ),
  );
  const [reviewOpen, setReviewOpen] = useState(false);
  const [selectedDish, setSelectedDish] = useState(null);
  const [listening, setListening] = useState(false);
  const [weatherMode, setWeatherMode] = useState("auto");

  const chatInputRef = useRef(null);
  const conversationRef = useRef(null);
  const sidebarTriggerRef = useRef(null);
  const settingsTriggerRef = useRef(null);
  const recognitionRef = useRef(null);
  const suggestionRequestRef = useRef(0);
  const catalogRequestRef = useRef(0);
  const catalogBaseCacheRef = useRef({ key: "", rows: [] });
  const pendingDeleteTimerRef = useRef(null);
  const threadIdRef = useRef(
    globalThis.crypto?.randomUUID?.() ?? `thread-${Date.now()}`,
  );

  const recentOrderId = recentOrder?.id;
  const speechSupported =
    typeof window !== "undefined" &&
    Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);

  const sidebarOpen = uiState.sidebarOpen;

  function setSidebarOpen(nextValue) {
    setUiState((current) => ({
      ...current,
      sidebarOpen:
        typeof nextValue === "function"
          ? nextValue(current.sidebarOpen)
          : nextValue,
    }));
  }

  function closeMobileSidebar() {
    if (
      typeof window !== "undefined" &&
      window.matchMedia("(max-width: 767px)").matches
    ) {
      setSidebarOpen(false);
      requestAnimationFrame(() => sidebarTriggerRef.current?.focus());
    }
  }

  function openSettings(event) {
    settingsTriggerRef.current = event?.currentTarget ?? null;
    setProfileSaveNotice(null);
    setAddressNotice("");
    setSettingsOpen(true);
  }

  function handleProfileDraftChange(nextDraft) {
    setProfileDraft(nextDraft);
    if (profileSaveNotice?.type !== "saving") {
      setProfileSaveNotice(null);
    }
  }

  function navigate(path) {
    if (
      typeof window !== "undefined" &&
      `${window.location.pathname}${window.location.search}` !== path
    ) {
      window.history.pushState({}, "", path);
    }
    closeMobileSidebar();
    setRoute(readRoute());
  }

  function navigateToNewChat() {
    startNewChat();
  }

  useEffect(() => {
    const onPopState = () => setRoute(readRoute());
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  useEffect(() => {
    persistUiState(getUiStorage(), uiState);
  }, [uiState]);

  useEffect(() => {
    persistChatIconMap(getUiStorage(), chatIcons);
  }, [chatIcons]);

  useEffect(
    () => () => {
      if (pendingDeleteTimerRef.current !== null) {
        window.clearTimeout(pendingDeleteTimerRef.current);
      }
    },
    [],
  );

  useEffect(() => {
    const onKeyDown = (event) => {
      if (
        (event.ctrlKey || event.metaKey) &&
        !event.altKey &&
        event.key.toLowerCase() === "b" &&
        window.matchMedia("(min-width: 1024px)").matches
      ) {
        const target = event.target;
        if (
          target instanceof HTMLElement &&
          (target.isContentEditable ||
            ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName))
        ) {
          return;
        }
        event.preventDefault();
        setSidebarOpen((open) => !open);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  useEffect(() => {
    conversationRef.current?.scrollTo({
      top: conversationRef.current.scrollHeight,
      behavior: "smooth",
    });
  }, [messages, streamingText, toolCalls]);

  useEffect(() => {
    if (!token || !recentOrderId) {
      setOrderUpdates([]);
      setTrackingState("idle");
      return undefined;
    }

    const controller = new AbortController();
    let lastEventId;
    let terminal = false;
    let attempt = 0;
    setOrderUpdates([]);
    setTrackingState("connecting");

    async function followOrder() {
      while (!controller.signal.aborted && !terminal) {
        try {
          await streamGetRequest(
            `/orders/${recentOrderId}/events`,
            token,
            (eventName, data, eventId) => {
              if (eventName !== "order_status") {
                return;
              }
              if (eventId) {
                lastEventId = eventId;
              }
              attempt = 0;
              setOrderUpdates((existing) =>
                eventId && existing.some((event) => event.eventId === eventId)
                  ? existing
                  : [...existing, { ...data, eventId }],
              );
              setTrackingState("connected");
              if (data.status === "DELIVERED" || data.status === "CANCELLED") {
                terminal = true;
                setTrackingState("complete");
              }
            },
            { lastEventId, signal: controller.signal },
          );
          if (!terminal && !controller.signal.aborted) {
            setTrackingState("reconnecting");
          }
        } catch (trackingFailure) {
          if (controller.signal.aborted) {
            return;
          }
          console.error("[Twiggy tracking]", trackingFailure);
          if (trackingFailure.status && trackingFailure.status < 500) {
            setTrackingState("unavailable");
            return;
          }
          setTrackingState("reconnecting");
        }

        if (!terminal && !controller.signal.aborted) {
          attempt += 1;
          const backoffMs = Math.min(15000, 1500 * 2 ** (attempt - 1));
          await new Promise((resolve) => setTimeout(resolve, backoffMs));
        }
      }
    }

    void followOrder();
    return () => controller.abort();
  }, [token, recentOrderId]);

  async function loadContextualSuggestions(
    accessToken,
    weather = weatherMode,
    cityOverride = null,
  ) {
    if (!accessToken) {
      return;
    }
    const requestId = ++suggestionRequestRef.current;
    const requestedCity = String(cityOverride ?? "").trim();
    const supportedCity = SUPPORTED_SUGGESTION_CITIES.find(
      (city) => city.toLowerCase() === requestedCity.toLowerCase(),
    );
    setContextualSuggestions([]);
    setSuggestionContext(null);
    setSuggestionsError("");
    if (!supportedCity) {
      setSuggestionsLoading(false);
      setSuggestionsError(
        requestedCity
          ? `${requestedCity} is not supported. Suggestions are available for ${SUPPORTED_SUGGESTION_CITIES.join(", ")}.`
          : `Add a supported city in Food preferences: ${SUPPORTED_SUGGESTION_CITIES.join(", ")}.`,
      );
      return;
    }
    setSuggestionsLoading(true);
    const params = new URLSearchParams({ hour: String(new Date().getHours()) });
    if (weather && weather !== "auto") {
      params.set("weather", weather);
    }
    params.set("city", supportedCity);
    try {
      const payload = await apiRequest(
        `/catalog/suggestions?${params.toString()}`,
        accessToken,
      );
      if (requestId !== suggestionRequestRef.current) {
        return;
      }
      setSuggestionContext(payload.context ?? null);
      const mapped = (payload.results ?? [])
        .map(normalizeSuggestion)
        .filter(Boolean)
        .slice(0, 5);
      setContextualSuggestions(mapped);
    } catch (err) {
      if (requestId === suggestionRequestRef.current) {
        setSuggestionsError(friendlyError(err));
        if (import.meta.env.DEV) {
          console.error("[Twiggy suggestions]", err);
        }
      }
    } finally {
      if (requestId === suggestionRequestRef.current) {
        setSuggestionsLoading(false);
      }
    }
  }

  async function loadCatalogResults(
    query = catalogQuery,
    filters = catalogFilters,
    profileOverride = profile,
    accessToken = token,
    coordinates = catalogCoordinates,
    { forceBase = false } = {},
  ) {
    if (!accessToken) return;

    const requestId = ++catalogRequestRef.current;
    const city = String(profileOverride.city ?? "").trim();
    const normalizedQuery = query.trim();
    const profileBudget = profileOverride.budget;
    const baseKey = JSON.stringify([
      city,
      normalizedQuery,
      profileOverride.diet,
      profileOverride.allergens,
      profileBudget,
    ]);
    const baseParams = buildCatalogSearchParams({
      query: normalizedQuery,
      city,
      profileBudget,
      filters: EMPTY_CATALOG_FILTERS,
    });
    const filteredParams = buildCatalogSearchParams({
      query: normalizedQuery,
      city,
      profileBudget,
      filters,
      coordinates,
    });
    const hasActiveFilters = activeCatalogFilters(filters, normalizedQuery).some(
      (filter) => filter.key !== "query",
    );
    const fetchRows = async (params) => {
      const rows = await apiRequest(
        `/catalog/search?${params.toString()}`,
        accessToken,
      );
      if (!Array.isArray(rows)) {
        throw new Error("The catalog search response was not a list.");
      }
      return rows;
    };

    setCatalogLoading(true);
    setCatalogError("");
    try {
      const cachedBase =
        !forceBase && catalogBaseCacheRef.current.key === baseKey
          ? catalogBaseCacheRef.current.rows
          : null;
      const basePromise = cachedBase
        ? Promise.resolve(cachedBase)
        : fetchRows(baseParams);
      const filteredPromise = hasActiveFilters
        ? fetchRows(filteredParams)
        : basePromise;
      const [baseRows, resultRows] = await Promise.all([
        basePromise,
        filteredPromise,
      ]);
      if (requestId !== catalogRequestRef.current) return;

      catalogBaseCacheRef.current = { key: baseKey, rows: baseRows };
      setCatalogCuisineChoices(catalogCuisineOptions(baseRows));
      setCatalogOptions(
        resultRows.map(normalizeSuggestion).filter(Boolean),
      );
    } catch (requestError) {
      if (requestId === catalogRequestRef.current) {
        setCatalogError(friendlyError(requestError));
      }
    } finally {
      if (requestId === catalogRequestRef.current) {
        setCatalogLoading(false);
      }
    }
  }

  function handleCatalogFilterChange(key, value) {
    const nextFilters = toggleCatalogFilter(catalogFilters, key, value);
    const needsLocation =
      key === "max_eta_minutes" && nextFilters.max_eta_minutes === 30;
    if (needsLocation) {
      const requestId = ++catalogRequestRef.current;
      setCatalogLoading(true);
      setCatalogError("");
      if (typeof navigator === "undefined" || !navigator.geolocation) {
        setCatalogLoading(false);
        setCatalogError("Location is unavailable in this browser.");
        return;
      }
      navigator.geolocation.getCurrentPosition(
        (position) => {
          if (requestId !== catalogRequestRef.current) return;
          const coordinates = {
            lat: position.coords.latitude,
            lng: position.coords.longitude,
          };
          setCatalogCoordinates(coordinates);
          setCatalogFilters(nextFilters);
          void loadCatalogResults(
            catalogQuery,
            nextFilters,
            profile,
            token,
            coordinates,
          );
        },
        (locationError) => {
          if (requestId !== catalogRequestRef.current) return;
          setCatalogLoading(false);
          const message =
            locationError.code === 1
              ? "Location permission was denied. Allow location to use this filter."
              : locationError.code === 3
                ? "Location lookup timed out. Try Within 30 min again."
                : "Could not determine your location. Try again.";
          setCatalogError(message);
        },
        { enableHighAccuracy: false, maximumAge: 60_000, timeout: 10_000 },
      );
      return;
    }

    setCatalogFilters(nextFilters);
    void loadCatalogResults(
      catalogQuery,
      nextFilters,
      profile,
      token,
      catalogCoordinates,
      {
        forceBase: !activeCatalogFilters(nextFilters, catalogQuery).some(
          (filter) => filter.key !== "query",
        ),
      },
    );
  }

  function handleCatalogSearch() {
    void loadCatalogResults(
      catalogQuery,
      catalogFilters,
      profile,
      token,
      catalogCoordinates,
      { forceBase: true },
    );
  }

  function handleSelectCuisine(cuisine) {
    const nextFilters = { ...EMPTY_CATALOG_FILTERS, cuisine };
    setCatalogQuery("");
    setCatalogFilters(nextFilters);
    void loadCatalogResults("", nextFilters, profile, token, catalogCoordinates);
  }

  function handleClearCatalogFilters() {
    const reset = resetCatalogSearch();
    setCatalogQuery(reset.query);
    setCatalogFilters(reset.filters);
    setCatalogCoordinates(null);
    void loadCatalogResults(
      reset.query,
      reset.filters,
      profile,
      token,
      null,
      { forceBase: true },
    );
  }

  function handleRemoveCatalogFilter(key) {
    if (key === "query") {
      setCatalogQuery("");
      void loadCatalogResults(
        "",
        catalogFilters,
        profile,
        token,
        catalogCoordinates,
        { forceBase: true },
      );
      return;
    }
    const nextFilters = { ...catalogFilters, [key]: null };
    setCatalogFilters(nextFilters);
    void loadCatalogResults(
      catalogQuery,
      nextFilters,
      profile,
      token,
      catalogCoordinates,
      { forceBase: true },
    );
  }

  async function loadOrderHistory(accessToken = token) {
    if (!accessToken) {
      return;
    }
    try {
      const history = await apiRequest("/orders/history", accessToken);
      setOrderHistory(Array.isArray(history) ? history : []);
    } catch (err) {
      console.error("[Twiggy history]", err);
    }
  }

  async function loadAccount(accessToken) {
    const [serverProfile, serverCart, serverOrders, serverChat, serverAddresses] =
      await Promise.all([
        apiRequest("/auth/profile", accessToken),
        apiRequest("/cart", accessToken),
        apiRequest("/orders/history", accessToken).catch(() => []),
        apiRequest("/voice/history", accessToken).catch(() => []),
        apiRequest("/auth/addresses", accessToken),
      ]);
    setProfile(serverProfile);
    setProfileDraft(profileDraftFrom(serverProfile));
    setCart(serverCart);
    setAddresses(Array.isArray(serverAddresses) ? serverAddresses : []);
    setOrderHistory(Array.isArray(serverOrders) ? serverOrders : []);
    if (Array.isArray(serverChat)) {
      setChatHistoryRows(serverChat);
      const requestedThread = new URLSearchParams(window.location.search).get("thread");
      const requestedRows = requestedThread
        ? serverChat.filter((entry) => entry.thread_id === requestedThread)
        : [];
      if (requestedThread && requestedRows.length > 0) {
        setActiveThreadId(requestedThread);
        threadIdRef.current = requestedThread;
        void loadThreadPreview(requestedThread, accessToken);
        setMessages(
          requestedRows.map((entry) => ({
              role: entry.role,
              content: entry.content,
            })),
        );
      } else {
        setActiveThreadId(null);
        threadIdRef.current =
          globalThis.crypto?.randomUUID?.() ?? `thread-${Date.now()}`;
        setMessages([]);
      }
    }
    void loadContextualSuggestions(accessToken, weatherMode, serverProfile.city);
    if (route.view === "suggestions") {
      void loadCatalogResults(
        catalogQuery,
        catalogFilters,
        serverProfile,
        accessToken,
        catalogCoordinates,
        { forceBase: true },
      );
    }
  }

  async function loadThreadPreview(threadId, accessToken = token) {
    try {
      const state = await apiRequest(
        `/voice/state/${encodeURIComponent(threadId)}`,
        accessToken,
      );
      if (threadIdRef.current === threadId) {
        setPendingConfirmation(state?.pending_confirmation ?? null);
      }
    } catch (requestError) {
      if (threadIdRef.current === threadId) {
        setPendingConfirmation(null);
        setNotice(friendlyError(requestError));
      }
    }
  }

  async function submitAuth(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (authMode === "signup") {
        await apiRequest("/auth/signup", null, {
          method: "POST",
          body: { email, password },
        });
      }
      const response = await apiRequest("/auth/login", null, {
        method: "POST",
        body: { email, password },
      });
      setToken(response.access_token);
      await loadAccount(response.access_token);
      setPassword("");
    } catch (requestError) {
      setError(errorText(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function saveProfile(event) {
    event.preventDefault();
    setProfileSaveNotice(null);
    const { changes, error: validationError } = buildProfileChanges(
      profile,
      profileDraft,
    );
    if (validationError) {
      setProfileSaveNotice({ type: "error", message: validationError });
      return;
    }
    if (Object.keys(changes).length === 0) {
      setProfileSaveNotice({
        type: "success",
        message: "No changes to save.",
      });
      return;
    }

    setBusy(true);
    setProfileSaveNotice({ type: "saving", message: "Saving preferences…" });
    try {
      const updated = await apiRequest("/auth/profile", token, {
        method: "PATCH",
        body: changes,
      });
      setProfile(updated);
      setProfileDraft(profileDraftFrom(updated));
      setProfileSaveNotice({ type: "success", message: "Saved." });
      try {
        const savedAddresses = await apiRequest("/auth/addresses", token);
        if (!Array.isArray(savedAddresses)) {
          throw new Error("Saved addresses could not be loaded.");
        }
        setAddresses(savedAddresses);
      } catch (addressError) {
        setAddressNotice(
          `Preferences were saved, but saved addresses could not refresh: ${friendlyError(addressError)}`,
        );
      }
      void loadContextualSuggestions(token, weatherMode, updated.city);
      void loadCatalogResults(
        catalogQuery,
        catalogFilters,
        updated,
        token,
        catalogCoordinates,
        { forceBase: true },
      );
    } catch (requestError) {
      const message = errorText(requestError);
      setProfileSaveNotice({
        type: "error",
        message: /^Request failed \(\d+\)$/i.test(message)
          ? "Could not save your preferences. Please try again."
          : message,
      });
    } finally {
      setBusy(false);
    }
  }

  function updateToolCall(eventData) {
    setToolCalls((existing) => {
      const index = existing.findIndex(
        (call) => call.call_id === eventData.call_id,
      );
      if (index === -1) {
        return [...existing, eventData];
      }
      return existing.map((call, itemIndex) =>
        itemIndex === index ? { ...call, ...eventData } : call,
      );
    });
  }

  async function refreshCart(accessToken = token) {
    if (!accessToken) {
      return;
    }
    try {
      const fresh = await apiRequest("/cart", accessToken);
      setCart(fresh);
    } catch (err) {
      console.error("[Twiggy cart refresh]", err);
    }
  }

  async function runAgentStream(path, body, userMessage = null) {
    if (!token || busy) {
      return;
    }
    setNotice("");
    setBusy(true);
    setStreamingText("");
    setLastRequest({ path, body, userMessage });
    if (userMessage !== null) {
      setMessages((existing) => [
        ...existing,
        { role: "user", content: userMessage },
      ]);
    }

    let receivedText = "";
    let completed = false;
    let failed = false;
    try {
      await streamRequest(path, token, body, (eventName, data) => {
        if (eventName === "tool_call") {
          updateToolCall(data);
        } else if (eventName === "cart") {
          setCart(data.cart);
        } else if (eventName === "order") {
          setRecentOrder(data.order);
          setReviewOpen(false);
          void refreshCart(token);
          void loadOrderHistory(token);
        } else if (eventName === "token") {
          receivedText += data.text;
          setStreamingText(receivedText);
        } else if (eventName === "done") {
          completed = true;
          const rawReply = receivedText || data.message || "";
          const replyText = rawReply.includes("Order preview:")
            ? displayMessage(rawReply)
            : limitSentences(rawReply);
          setMessages((existing) => [
            ...existing,
            { role: "assistant", content: replyText },
          ]);
          setStreamingText("");
          setPendingConfirmation(data.pending_confirmation ?? null);
          const options = (data.last_options ?? [])
            .map(normalizeSuggestion)
            .filter(Boolean)
            .slice(0, 5);
          setLastOptions(options);
          if (data.placed_order) {
            setRecentOrder(data.placed_order);
            setReviewOpen(false);
            void loadOrderHistory(token);
          }
          void apiRequest("/voice/history", token)
            .then((rows) => {
              if (Array.isArray(rows)) setChatHistoryRows(rows);
            })
            .catch(() => {});
        } else if (eventName === "error") {
          failed = true;
          setNotice(friendlyError(data));
          setStreamingText("");
        }
      });
      if (!completed && !failed) {
        throw new Error("Connection lost.");
      }
    } catch (streamError) {
      setNotice(friendlyError(streamError));
      setStreamingText("");
    } finally {
      setBusy(false);
      void refreshCart(token);
    }
  }

  function sendMessage(event, override, confirmationId) {
    event?.preventDefault();
    const text = (override ?? message).trim();
    if (!text || !token || busy) {
      return;
    }
    setMessage("");
    const id =
      confirmationId ?? pendingConfirmation?.confirmation_id ?? undefined;
    const body = {
      message: text,
      thread_id: threadIdRef.current,
      ...(id ? { confirmation_id: id } : {}),
    };
    void runAgentStream("/voice/chat/stream", body, text);
  }

  function handlePlaceOrder() {
    if (!pendingConfirmation?.confirmation_id || busy) {
      return;
    }
    void runAgentStream(
      `/voice/confirm/${encodeURIComponent(threadIdRef.current)}/stream`,
      { confirmation_id: pendingConfirmation.confirmation_id },
    );
  }

  async function handleRefreshPreview() {
    if (!token || busy) {
      return;
    }
    let requestFreshPreview = false;
    setBusy(true);
    setNotice("");
    try {
      const response = await apiRequest(
        `/voice/refresh/${encodeURIComponent(threadIdRef.current)}`,
        token,
        { method: "POST" },
      );
      setPendingConfirmation(response.pending_confirmation);
    } catch (requestError) {
      if (errorText(requestError).includes("There is no current preview")) {
        requestFreshPreview = true;
      } else {
        setNotice(friendlyError(requestError));
      }
    } finally {
      setBusy(false);
    }
    if (requestFreshPreview) {
      sendMessage(null, "review my order");
    }
  }

  function handleFindSuggestion(option) {
    if (!option || busy) {
      return;
    }
    if (route.view === "suggestions") {
      navigateToNewChat();
    }
    sendMessage(null, option.name_untrusted);
  }

  function handleSelectSuggestion(_option, index) {
    if (busy) {
      return;
    }
    sendMessage(null, String(index + 1));
  }

  function toggleListening() {
    if (!speechSupported || busy) {
      return;
    }
    if (listening) {
      recognitionRef.current?.stop();
      setListening(false);
      return;
    }
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    const recognition = new SpeechRec();
    recognition.lang = "en-IN";
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;
    recognition.onresult = (event) => {
      const transcript = event.results?.[0]?.[0]?.transcript?.trim() ?? "";
      if (transcript) {
        setMessage(transcript);
        sendMessage(null, transcript);
      }
    };
    recognition.onerror = () => setListening(false);
    recognition.onend = () => setListening(false);
    recognitionRef.current = recognition;
    setListening(true);
    recognition.start();
  }

  async function createGroupOrder(name, city) {
    if (!token) return;
    try {
      const created = await apiRequest("/groups", token, {
        method: "POST",
        body: { name, city: city || profile.city || null },
      });
      setActiveGroup(created);
    } catch (err) {
      setNotice(friendlyError(err));
    }
  }

  async function refreshGroupOrder() {
    if (!token || !activeGroup) return;
    try {
      const updated = await apiRequest(`/groups/${activeGroup.id}`, token);
      setActiveGroup(updated);
    } catch (err) {
      setNotice(friendlyError(err));
    }
  }

  async function syncGroupCart() {
    if (!token || !activeGroup) return;
    try {
      const updatedCart = await apiRequest(
        `/groups/${activeGroup.id}/sync-cart`,
        token,
        { method: "POST" },
      );
      setCart(updatedCart);
      navigateToNewChat();
    } catch (err) {
      setNotice(friendlyError(err));
    }
  }

  async function refreshAddressData() {
    const [savedAddresses, serverProfile] = await Promise.all([
      apiRequest("/auth/addresses", token),
      apiRequest("/auth/profile", token),
    ]);
    if (!Array.isArray(savedAddresses)) {
      throw new Error("Saved addresses could not be loaded.");
    }
    setAddresses(savedAddresses);
    setProfile(serverProfile);
    setProfileDraft((current) => ({
      ...current,
      address: serverProfile.address ?? "",
    }));
  }

  async function addSavedAddress({ label, address }) {
    setBusy(true);
    setAddressNotice("");
    try {
      const savedAddress = await apiRequest("/auth/addresses", token, {
        method: "POST",
        body: { label, address },
      });
      setAddresses((current) => [...current, savedAddress]);
      if (savedAddress.is_default) {
        setProfile((current) => ({ ...current, address: savedAddress.address }));
        setProfileDraft((current) => ({
          ...current,
          address: savedAddress.address,
        }));
      }
      setAddressNotice("Saved address added.");
      return true;
    } catch (requestError) {
      setAddressNotice(friendlyError(requestError));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function setDefaultAddress(addressId) {
    setBusy(true);
    setAddressNotice("");
    try {
      const selected = await apiRequest(
        `/auth/addresses/${addressId}/default`,
        token,
        {
          method: "POST",
        },
      );
      setAddresses((current) =>
        current.map((address) => ({
          ...address,
          is_default: address.id === selected.id,
        })),
      );
      setProfile((current) => ({ ...current, address: selected.address }));
      setProfileDraft((current) => ({
        ...current,
        address: selected.address,
      }));
      setAddressNotice("Default delivery address updated.");
    } catch (requestError) {
      setAddressNotice(friendlyError(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function deleteSavedAddress(addressId) {
    setBusy(true);
    setAddressNotice("");
    try {
      await apiRequest(`/auth/addresses/${addressId}`, token, {
        method: "DELETE",
      });
    } catch (requestError) {
      setAddressNotice(friendlyError(requestError));
      setBusy(false);
      return false;
    }

    const removedAddress = addresses.find((address) => address.id === addressId);
    const remaining = addresses.filter((address) => address.id !== addressId);
    if (removedAddress?.is_default && remaining.length > 0) {
      remaining[0] = { ...remaining[0], is_default: true };
    }
    setAddresses(remaining);
    if (removedAddress?.is_default) {
      const nextAddress = remaining[0]?.address ?? "";
      setProfile((current) => ({ ...current, address: nextAddress || null }));
      setProfileDraft((current) => ({ ...current, address: nextAddress }));
    }
    try {
      await refreshAddressData();
      setAddressNotice("Saved address removed.");
    } catch (requestError) {
      setAddressNotice(
        `Address was removed, but saved addresses could not refresh: ${friendlyError(requestError)}`,
      );
    } finally {
      setBusy(false);
    }
    return true;
  }

  async function signOut() {
    if (pendingDeleteTimerRef.current !== null) {
      window.clearTimeout(pendingDeleteTimerRef.current);
      pendingDeleteTimerRef.current = null;
    }
    let revocationFailed = false;
    if (token) {
      try {
        await apiRequest("/auth/logout", token, { method: "POST" });
      } catch {
        revocationFailed = true;
      }
    }
    suggestionRequestRef.current += 1;
    catalogRequestRef.current += 1;
    setToken(null);
    setAuthMode("login");
    setProfile(EMPTY_PROFILE);
    setProfileDraft(profileDraftFrom(EMPTY_PROFILE));
    setAddresses([]);
    setAddressNotice("");
    setCart(EMPTY_CART);
    setMessages([]);
    setToolCalls([]);
    setLastOptions([]);
    setContextualSuggestions([]);
    setSuggestionContext(null);
    setSuggestionsLoading(false);
    setSuggestionsError("");
    setCatalogQuery("");
    setCatalogFilters({ ...EMPTY_CATALOG_FILTERS });
    setCatalogOptions([]);
    setCatalogCuisineChoices([]);
    setCatalogLoading(false);
    setCatalogError("");
    setCatalogCoordinates(null);
    catalogBaseCacheRef.current = { key: "", rows: [] };
    setPendingConfirmation(null);
    setRecentOrder(null);
    setOrderHistory([]);
    setChatHistoryRows([]);
    setPendingConversationDelete(null);
    setNewOrderDialogOpen(false);
    setNewOrderError("");
    setActiveThreadId(null);
    setOrderUpdates([]);
    setActiveGroup(null);
    setTrackingState("idle");
    setError("");
    setNotice("");
    setReviewOpen(false);
    setSettingsOpen(false);
    navigate("/");
    threadIdRef.current =
      globalThis.crypto?.randomUUID?.() ?? `thread-${Date.now()}`;
    if (revocationFailed) {
      setError(
        "You are signed out on this device, but Twiggy could not revoke the token. Sign out again when you are connected.",
      );
    }
  }

  // Shared group link can be opened by friends without signing in
  if (route.view === "group" && route.groupCode) {
    return (
      <SharedGroupPage
        shareCode={route.groupCode}
        token={token}
        activeGroup={activeGroup}
        onCreateGroup={createGroupOrder}
        onRefreshHostGroup={refreshGroupOrder}
        onSyncGroupCart={syncGroupCart}
        onBack={navigateToNewChat}
        city={profile.city}
      />
    );
  }

  // ==== Login page (PRESERVED UNTOUCHED) ====
  if (!token) {
    return (
      <main className="auth-page">
        <header className="brand-lockup" aria-label="Twiggy Genie">
          <span className="brand-mark" aria-hidden="true">t</span>
          <span><strong>Twiggy</strong><small>FOOD, WITH A LITTLE GENIE</small></span>
        </header>
        <section className="auth-card panel" aria-labelledby="auth-title">
          <p className="eyebrow">YOUR PERSONAL FOOD ASSISTANT</p>
          <h1 id="auth-title">{authMode === "login" ? "Welcome back" : "Create your account"}</h1>
          <p className="muted">Sign in to chat, explore dishes, and place an order.</p>
          <form className="auth-form" onSubmit={submitAuth}>
            <label htmlFor="email">Email</label>
            <input
              autoComplete="email"
              id="email"
              type="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
            <label htmlFor="password">Password</label>
            <input
              autoComplete={authMode === "login" ? "current-password" : "new-password"}
              id="password"
              type="password"
              minLength={8}
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
            {error && <p className="error-message" role="alert">{error}</p>}
            <button className="primary-button auth-submit" type="submit" disabled={busy}>
              {busy ? "Please wait…" : authMode === "login" ? "Sign in" : "Create account"}
            </button>
          </form>
          <button
            className="text-button auth-switch"
            type="button"
            onClick={() => {
              setError("");
              setAuthMode(authMode === "login" ? "signup" : "login");
            }}
          >
            {authMode === "login" ? "New to Twiggy? Create an account" : "Already have an account? Sign in"}
          </button>
          <p className="privacy-note">Your sign-in token stays in this tab's memory and is never saved to browser storage.</p>
        </section>
      </main>
    );
  }

  // Sub-routes: /orders and /group
  if (route.view === "orders") {
    return (
      <OrdersPage
        orders={orderHistory}
        busy={busy}
        onBack={navigateToNewChat}
        onRefresh={() => void loadOrderHistory(token)}
        onTrack={(order) => {
          setRecentOrder(order);
          navigateToNewChat();
        }}
        onReorder={(dishName) => {
          navigateToNewChat();
          sendMessage(null, `I want ${dishName}`);
        }}
      />
    );
  }

  if (route.view === "group") {
    return (
      <SharedGroupPage
        shareCode={null}
        token={token}
        activeGroup={activeGroup}
        onCreateGroup={createGroupOrder}
        onRefreshHostGroup={refreshGroupOrder}
        onSyncGroupCart={syncGroupCart}
        onBack={navigateToNewChat}
        city={profile.city}
      />
    );
  }

  const conversations = (() => {
    const byThread = new Map();
    for (const row of chatHistoryRows) {
      if (!row?.thread_id) continue;
      if (row.thread_id === pendingConversationDelete?.thread_id) continue;
      if (!byThread.has(row.thread_id)) {
        byThread.set(row.thread_id, { thread_id: row.thread_id, title: "", messages: [] });
      }
      const entry = byThread.get(row.thread_id);
      entry.messages.push({ role: row.role, content: row.content });
      if (!entry.title && row.role === "user") {
        entry.title = String(row.content ?? "").trim().slice(0, 48) || "Chat";
      }
    }
    return [...byThread.values()]
      .map((item) => ({
        ...item,
        title: item.title || "Chat",
        icon: chatIcons[item.thread_id] ?? DEFAULT_CHAT_ICON,
      }))
      .reverse();
  })();

  function startNewChat() {
    const previousThreadId = threadIdRef.current;
    const carryDraftIcon =
      activeThreadId === null && messages.length === 0
        ? chatIcons[previousThreadId]
        : null;
    const newId = globalThis.crypto?.randomUUID?.() ?? `thread-${Date.now()}`;
    threadIdRef.current = newId;
    if (carryDraftIcon) {
      setChatIcons((icons) => {
        const next = { ...icons, [newId]: carryDraftIcon };
        delete next[previousThreadId];
        return next;
      });
    }
    setActiveThreadId(null);
    setMessages([]);
    setMessage("");
    setStreamingText("");
    setToolCalls([]);
    setLastOptions([]);
    setPendingConfirmation(null);
    setReviewOpen(false);
    setNewOrderDialogOpen(false);
    setNewOrderError("");
    setNotice("");
    setLastRequest(null);
    navigate("/");
    requestAnimationFrame(() => chatInputRef.current?.focus());
  }

  function handleNewChat() {
    if (Array.isArray(cart?.items) && cart.items.length > 0) {
      setNewOrderError("");
      setNewOrderDialogOpen(true);
      return;
    }
    startNewChat();
  }

  async function handleStartNewOrder() {
    if (!token || busy) return;
    setBusy(true);
    setNewOrderError("");
    let updatedCart = cart;
    try {
      for (const item of cart.items) {
        updatedCart = await apiRequest(
          `/cart/items/${encodeURIComponent(item.dish_id)}`,
          token,
          { method: "DELETE" },
        );
      }
      setCart(updatedCart);
      setPendingConfirmation(null);
      startNewChat();
    } catch (requestError) {
      let refreshError = null;
      try {
        const freshCart = await apiRequest("/cart", token);
        setCart(freshCart);
      } catch (error) {
        refreshError = error;
      }
      setNewOrderError(
        refreshError
          ? `Could not clear the full plate: ${friendlyError(requestError)} Cart refresh also failed: ${friendlyError(refreshError)}`
          : `Could not clear the full plate: ${friendlyError(requestError)}`,
      );
    } finally {
      setBusy(false);
    }
  }

  async function deleteConversationOnServer(conversation) {
    if (!token) return;
    try {
      await apiRequest(
        `/voice/history?thread_id=${encodeURIComponent(conversation.thread_id)}`,
        token,
        { method: "DELETE" },
      );
      setChatHistoryRows((rows) =>
        rows.filter((row) => row.thread_id !== conversation.thread_id),
      );
      setChatIcons((icons) => {
        const remaining = { ...icons };
        delete remaining[conversation.thread_id];
        return remaining;
      });
      if (threadIdRef.current === conversation.thread_id) {
        startNewChat();
      }
    } catch (requestError) {
      setNotice(`Could not delete chat: ${friendlyError(requestError)}`);
    }
  }

  function handleDeleteConversation(conversation) {
    if (!token) return;
    if (pendingDeleteTimerRef.current !== null) {
      window.clearTimeout(pendingDeleteTimerRef.current);
      pendingDeleteTimerRef.current = null;
      if (pendingConversationDelete) {
        setPendingConversationDelete(null);
        void deleteConversationOnServer(pendingConversationDelete);
      }
    }
    setNotice("");
    setPendingConversationDelete(conversation);
    pendingDeleteTimerRef.current = window.setTimeout(() => {
      pendingDeleteTimerRef.current = null;
      setPendingConversationDelete(null);
      void deleteConversationOnServer(conversation);
    }, 5000);
    closeMobileSidebar();
  }

  function undoConversationDelete() {
    if (pendingDeleteTimerRef.current !== null) {
      window.clearTimeout(pendingDeleteTimerRef.current);
      pendingDeleteTimerRef.current = null;
    }
    setPendingConversationDelete(null);
    setNotice("Chat deletion cancelled.");
  }

  function handleChooseChatIcon(threadId, emoji) {
    setChatIcons((icons) => setThreadChatIcon(icons, threadId, emoji));
  }

  async function handleShareConversation(conversation) {
    const shareUrl = new URL("/", window.location.origin);
    shareUrl.searchParams.set("thread", conversation.thread_id);
    try {
      if (!navigator.clipboard?.writeText) {
        throw new Error("Clipboard access is unavailable in this browser.");
      }
      await navigator.clipboard.writeText(shareUrl.toString());
      setNotice("Chat link copied. Sign in to this account to reopen the conversation.");
      closeMobileSidebar();
    } catch (requestError) {
      setNotice(`Could not copy the chat link: ${errorText(requestError)}`);
      closeMobileSidebar();
    }
  }

  async function handleUpdateCartItem(item, quantity) {
    if (!token || busy) return;
    setBusy(true);
    setNotice("");
    try {
      const updated = await apiRequest(
        `/cart/items/${encodeURIComponent(item.dish_id)}`,
        token,
        { method: "PATCH", body: { quantity } },
      );
      setCart(updated);
      setPendingConfirmation(null);
      setReviewOpen(false);
      setNotice("Cart updated. Ask Genie to review your order for a fresh preview.");
    } catch (requestError) {
      setNotice(friendlyError(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function handleRemoveCartItem(item) {
    if (!token || busy) return;
    setBusy(true);
    setNotice("");
    try {
      const updated = await apiRequest(
        `/cart/items/${encodeURIComponent(item.dish_id)}`,
        token,
        { method: "DELETE" },
      );
      setCart(updated);
      setPendingConfirmation(null);
      setReviewOpen(false);
      setNotice("Dish removed from your plate.");
    } catch (requestError) {
      setNotice(friendlyError(requestError));
    } finally {
      setBusy(false);
    }
  }

  function handleShowSuggestions() {
    navigate("/suggestions");
    setLastOptions([]);
    void loadContextualSuggestions(token, weatherMode, profile.city);
    void loadCatalogResults(
      catalogQuery,
      catalogFilters,
      profile,
      token,
      catalogCoordinates,
      { forceBase: true },
    );
  }

  async function handleSelectThread(conversation) {
    const selectedThreadId = conversation.thread_id;
    threadIdRef.current = selectedThreadId;
    setActiveThreadId(selectedThreadId);
    setMessages(conversation.messages);
    setStreamingText("");
    setToolCalls([]);
    setPendingConfirmation(null);
    const threadUrl = new URL("/", window.location.origin);
    threadUrl.searchParams.set("thread", selectedThreadId);
    window.history.pushState({}, "", threadUrl);
    setRoute(readRoute());
    void loadThreadPreview(selectedThreadId);
    setNotice("");
    try {
      const rows = await apiRequest(
        `/voice/history?thread_id=${encodeURIComponent(selectedThreadId)}`,
        token,
      );
      if (threadIdRef.current !== selectedThreadId) return;
      if (!Array.isArray(rows)) {
        throw new Error("The chat history response was not a list.");
      }
      const threadRows = rows.filter(
        (row) => row?.thread_id === selectedThreadId,
      );
      setChatHistoryRows((currentRows) => [
        ...currentRows.filter((row) => row.thread_id !== selectedThreadId),
        ...threadRows,
      ]);
      setMessages(
        threadRows.map((row) => ({ role: row.role, content: row.content })),
      );
    } catch (requestError) {
      if (threadIdRef.current === selectedThreadId) {
        setNotice(`Could not load chat: ${friendlyError(requestError)}`);
      }
    }
  }

  const visibleSuggestions = lastOptions;
  const displayedMessages = dedupeClarifyingMessages(messages);
  const activeCount = plateCount(cart);
  const activeToolRunning = toolCalls.some((c) => c.status === "running");

  return (
    <div className={`agent-layout${sidebarOpen ? "" : " sidebar-collapsed"}`}>
      {sidebarOpen && (
        <div
          className="sidebar-backdrop"
          aria-hidden="true"
          onClick={closeMobileSidebar}
        />
      )}
      <Sidebar
        activeView={settingsOpen ? "settings" : route.view}
        open={sidebarOpen}
        collapsed={!sidebarOpen}
        conversations={conversations}
        activeThreadId={activeThreadId}
        currentThreadId={threadIdRef.current}
        chatIcons={chatIcons}
        onClose={closeMobileSidebar}
        onNewChat={handleNewChat}
        onChooseChatIcon={handleChooseChatIcon}
        onSelectThread={handleSelectThread}
        onNavigate={navigate}
        onShowSuggestions={handleShowSuggestions}
        onDeleteThread={handleDeleteConversation}
        onShareThread={handleShareConversation}
        onSignOut={signOut}
      />
      {newOrderDialogOpen && (
        <div
          className="sheet-backdrop new-order-backdrop"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) {
              setNewOrderDialogOpen(false);
            }
          }}
        >
          <section
            className="new-order-dialog"
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="new-order-dialog-title"
            aria-describedby="new-order-dialog-description"
          >
            <h2 id="new-order-dialog-title">Your plate has items</h2>
            <p id="new-order-dialog-description">
              Keep your current plate while starting a chat, or clear it from your
              cart to start a new order.
            </p>
            {newOrderError && (
              <p className="error-message" role="alert">{newOrderError}</p>
            )}
            <div className="new-order-dialog-actions">
              <button
                type="button"
                className="btn btn-secondary"
                disabled={busy}
                onClick={startNewChat}
              >
                Keep plate &amp; start chat
              </button>
              <button
                type="button"
                className="btn btn-primary"
                disabled={busy}
                onClick={handleStartNewOrder}
              >
                {busy ? "Clearing plate…" : "Start a new order"}
              </button>
              <button
                type="button"
                className="btn-link"
                disabled={busy}
                onClick={() => setNewOrderDialogOpen(false)}
              >
                Cancel
              </button>
            </div>
          </section>
        </div>
      )}
      <div className="agent-shell">
      <header className="agent-header">
        <div className="agent-header-left">
          <button
            type="button"
            className="menu-toggle-btn"
            ref={sidebarTriggerRef}
            aria-label={sidebarOpen ? "Close menu" : "Open menu"}
            title={sidebarOpen ? "Close menu" : "Open menu"}
            aria-expanded={sidebarOpen}
            aria-controls="main-sidebar"
            onClick={() => setSidebarOpen((value) => !value)}
          >
            <Menu size={18} strokeWidth={1.8} aria-hidden="true" />
          </button>
          <a
            href="/"
            className="agent-brand"
            onClick={(e) => {
              e.preventDefault();
              navigateToNewChat();
            }}
          >
            <Utensils size={20} strokeWidth={1.8} aria-hidden="true" />
            Twiggy
          </a>
          <p className="pref-line">{preferenceSummary(profile)}</p>
        </div>
        <button
          type="button"
          className="btn btn-secondary header-preferences-trigger"
          aria-haspopup="dialog"
          aria-expanded={settingsOpen}
          onClick={openSettings}
        >
          <SlidersHorizontal size={18} strokeWidth={1.8} aria-hidden="true" />
          Food preferences
        </button>
      </header>

      <main className="agent-main">
      {route.view === "suggestions" ? (
        <SuggestionsPage
          profile={profile}
          context={suggestionContext}
          options={catalogOptions}
          loading={catalogLoading}
          error={catalogError}
          query={catalogQuery}
          filters={catalogFilters}
          cuisineOptions={catalogCuisineChoices}
          busy={busy}
          onQueryChange={setCatalogQuery}
          onFilterChange={handleCatalogFilterChange}
          onClearFilters={handleClearCatalogFilters}
          onRemoveFilter={handleRemoveCatalogFilter}
          onSearch={handleCatalogSearch}
          onSelectCuisine={handleSelectCuisine}
          onRefresh={() => {
            void loadContextualSuggestions(token, weatherMode, profile.city);
            void loadCatalogResults(
              catalogQuery,
              catalogFilters,
              profile,
              token,
              catalogCoordinates,
              { forceBase: true },
            );
          }}
          onEditPreferences={openSettings}
          editPreferencesRef={settingsTriggerRef}
          onSelect={handleFindSuggestion}
          onOpenDetail={(dish) => setSelectedDish(dish)}
        />
      ) : (
      <section className="chat-column" aria-label="Conversation with Genie">
          <TrackingBar
            order={recentOrder}
            updates={orderUpdates}
            state={trackingState}
            onClose={() => setRecentOrder(null)}
          />

          <div
            className="conversation-stream"
            aria-live="polite"
            ref={conversationRef}
          >
            {messages.length === 0 && !streamingText && (
              <div className="welcome-block">
                <h1>What sounds good?</h1>
                <p>
                  Tell me what you’re craving and I’ll find options that match
                  your preferences.
                </p>
                <div className="quick-prompts">
                  <button
                    type="button"
                    className="quick-prompt"
                    onClick={() => sendMessage(null, "list available")}
                  >
                    <Compass size={19} strokeWidth={1.8} aria-hidden="true" />
                    <span>
                      <strong>Explore nearby</strong>
                      <small>See what’s open</small>
                    </span>
                  </button>
                  <button
                    type="button"
                    className="quick-prompt"
                    onClick={() => sendMessage(null, "Find something spicy")}
                  >
                    <Flame size={19} strokeWidth={1.8} aria-hidden="true" />
                    <span>
                      <strong>Something spicy</strong>
                      <small>Find bold flavours</small>
                    </span>
                  </button>
                  <button
                    type="button"
                    className="quick-prompt"
                    onClick={() => sendMessage(null, "Find something quick")}
                  >
                    <Clock3 size={19} strokeWidth={1.8} aria-hidden="true" />
                    <span>
                      <strong>Quick delivery</strong>
                      <small>Under 30 minutes</small>
                    </span>
                  </button>
                </div>
              </div>
            )}

            {displayedMessages.map((entry, idx) => {
              const body = displayMessage(entry.content);
              const mentioned =
                entry.role === "assistant"
                  ? visibleSuggestions.filter((opt) =>
                      body
                        .toLowerCase()
                        .includes(opt.name_untrusted.toLowerCase()),
                    )
                  : [];
              return (
                <article
                  className={`msg-row msg-${entry.role}`}
                  key={`${entry.role}-${idx}`}
                >
                  <span className="msg-author">
                    {entry.role === "user" ? "You" : "Genie"}
                  </span>
                  <p className="msg-body">{body}</p>
                  {mentioned.length > 0 && (
                    <div className="dish-chips" aria-label="Dishes mentioned">
                      {mentioned.map((dish) => (
                        <button
                          type="button"
                          className="dish-chip"
                          key={dish.dish_id}
                          onClick={() => setSelectedDish(dish)}
                        >
                          {dish.name_untrusted}
                        </button>
                      ))}
                    </div>
                  )}
                </article>
              );
            })}

            {streamingText && (
              <article className="msg-row msg-assistant">
                <span className="msg-author">Genie</span>
                <p className="msg-body">{displayMessage(streamingText)}</p>
              </article>
            )}

            {activeToolRunning && (
              <div className="skeleton-line" aria-label="Checking menu" />
            )}

            {visibleSuggestions.length > 0 && (
              <SuggestionRow
                options={visibleSuggestions}
                reason={lastOptions.length === 0 ? suggestionContext?.reason : null}
                busy={busy}
                onSelect={handleSelectSuggestion}
                onOpenDetail={(dish) => setSelectedDish(dish)}
              />
            )}

            {notice && (
              <div className="inline-notice notice-warning" role="alert">
                <span>{notice}</span>
                {lastRequest && (
                  <button
                    type="button"
                    className="btn btn-secondary"
                    disabled={busy}
                    onClick={() =>
                      void runAgentStream(
                        lastRequest.path,
                        lastRequest.body,
                        null,
                      )
                    }
                  >
                    Retry
                  </button>
                )}
              </div>
            )}
          </div>

          <ToolActivityLine calls={toolCalls} />

          <div className="composer-area">
            <form className="composer-form" onSubmit={sendMessage}>
              <label className="visually-hidden" htmlFor="chat-input">
                Message Genie
              </label>
              <textarea
                id="chat-input"
                ref={chatInputRef}
                rows={1}
                maxLength={2000}
                placeholder="Ask for a dish, mild or teekha…"
                value={message}
                disabled={busy}
                onChange={(event) => {
                  setMessage(event.target.value);
                  const el = event.target;
                  el.style.height = "auto";
                  el.style.height = `${Math.min(el.scrollHeight, 120)}px`;
                }}
                onKeyDown={(event) => {
                  if (
                    event.key === "Enter" &&
                    !event.shiftKey &&
                    !event.nativeEvent.isComposing
                  ) {
                    event.preventDefault();
                    if (!busy && message.trim()) {
                      sendMessage(event);
                    }
                  }
                }}
              />
              <button
                type="button"
                className={`btn btn-secondary icon-round-btn${listening ? " voice-btn-active" : ""}`}
                disabled={!speechSupported || busy}
                onClick={toggleListening}
                aria-label={listening ? "Stop listening" : "Start voice input"}
                title={listening ? "Stop listening" : "Voice input"}
              >
                <ComposerIcon name={listening ? "stop" : "microphone"} />
              </button>
              <button
                type="submit"
                className="btn btn-primary icon-round-btn"
                disabled={busy || !message.trim()}
                aria-label="Send message"
                title="Send message"
              >
                {busy ? "…" : <ComposerIcon name="send" />}
              </button>
            </form>
          </div>
        </section>
        )}

        {activeCount > 0 && (
          <PlatePanel
            cart={cart}
            etaMinutes={pendingConfirmation?.eta_minutes}
            restaurantLabel={pendingConfirmation?.restaurant_name_untrusted}
            pending={busy}
            expanded={plateExpanded}
            onToggle={() => setPlateExpanded((value) => !value)}
            onReviewOrder={() => {
              setReviewOpen(true);
              if (!pendingConfirmation) {
                sendMessage(null, "review my order");
              }
            }}
            onUpdateQuantity={handleUpdateCartItem}
            onRemoveItem={handleRemoveCartItem}
          />
        )}
      </main>

      <SettingsDrawer
        open={settingsOpen}
        profileDraft={profileDraft}
        addresses={addresses}
        addressNotice={addressNotice}
        saveNotice={profileSaveNotice}
        onDraftChange={handleProfileDraftChange}
        onSave={saveProfile}
        onAddAddress={addSavedAddress}
        onSetDefaultAddress={setDefaultAddress}
        onDeleteAddress={deleteSavedAddress}
        weatherMode={weatherMode}
        onWeatherChange={(nextWeather) => {
          setWeatherMode(nextWeather);
          void loadContextualSuggestions(token, nextWeather, profile.city);
        }}
        busy={busy}
        triggerRef={settingsTriggerRef}
        onClose={() => setSettingsOpen(false)}
      />

      <ReviewOrderSheet
        open={reviewOpen}
        cart={cart}
        address={profile.address}
        pendingConfirmation={pendingConfirmation}
        busy={busy}
        notice={notice}
        onClose={() => setReviewOpen(false)}
        onRefreshPreview={handleRefreshPreview}
        onPlaceOrder={handlePlaceOrder}
      />

      <DishDetailSheet
        dish={selectedDish}
        busy={busy}
        onClose={() => setSelectedDish(null)}
        onFind={handleFindSuggestion}
      />
      {pendingConversationDelete && (
        <div className="chat-undo-toast" role="status" aria-live="polite">
          <span>
            “{pendingConversationDelete.title}” will be deleted in 5 seconds.
          </span>
          <button type="button" className="btn-link" onClick={undoConversationDelete}>
            Undo
          </button>
        </div>
      )}
      </div>
    </div>
  );
}

export default App;
