export const NETWORK_ERROR_MESSAGE =
  "Can't reach the Twiggy server. Check your connection and try again.";

function readRawBaseUrl(): string {
  const viteValue =
    typeof import.meta !== "undefined" && import.meta.env
      ? import.meta.env.VITE_API_BASE_URL
      : undefined;
  if (typeof viteValue === "string") {
    return viteValue.trim();
  }
  if (typeof process !== "undefined" && process.env?.VITE_API_BASE_URL) {
    return process.env.VITE_API_BASE_URL.trim();
  }
  return "";
}

function isLocalhostHttp(parsed: URL): boolean {
  const host = parsed.hostname.toLowerCase();
  return (
    parsed.protocol === "http:" &&
    (host === "localhost" || host === "127.0.0.1" || host === "::1")
  );
}

export function validateApiBaseUrl(raw: string): string {
  const trimmed = (raw ?? "").trim().replace(/\/+$/, "");
  if (!trimmed) {
    throw new Error(
      "VITE_API_BASE_URL is required. Set it to an https:// URL (http://localhost is allowed in development).",
    );
  }
  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    throw new Error(
      "VITE_API_BASE_URL is not a valid URL. Use an https:// URL (http://localhost is allowed in development).",
    );
  }
  if (parsed.protocol !== "https:" && !isLocalhostHttp(parsed)) {
    throw new Error(
      "VITE_API_BASE_URL must start with https:// (http://localhost is allowed only in development).",
    );
  }
  return trimmed;
}

export const API_BASE_URL: string = validateApiBaseUrl(readRawBaseUrl());

export function apiUrl(path: string): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${API_BASE_URL}${normalizedPath}`;
}

export interface ApiFetchOptions extends RequestInit {
  token?: string | null;
}

export async function apiFetch(
  path: string,
  options: ApiFetchOptions = {},
): Promise<Response> {
  const { token, headers: rawHeaders, ...rest } = options;
  const headers = new Headers(rawHeaders);

  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!headers.has("Accept")) {
    headers.set("Accept", "application/json");
  }
  if (
    rest.body !== undefined &&
    typeof rest.body === "string" &&
    !headers.has("Content-Type")
  ) {
    headers.set("Content-Type", "application/json");
  }

  try {
    return await fetch(apiUrl(path), {
      ...rest,
      headers,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    throw new Error(NETWORK_ERROR_MESSAGE);
  }
}

export async function apiRequest(
  path: string,
  token: string | null,
  options: Omit<RequestInit, "body"> & { body?: unknown } = {},
): Promise<unknown> {
  const headers = new Headers(options.headers);
  if (options.body !== undefined) {
    headers.set("Content-Type", "application/json");
  }

  const response = await apiFetch(path, {
    ...options,
    token,
    headers,
    body:
      options.body !== undefined
        ? JSON.stringify(options.body)
        : undefined,
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(
      (data as { detail?: string; message?: string } | null)?.detail ??
        (data as { detail?: string; message?: string } | null)?.message ??
        `Request failed (${response.status})`,
    );
  }
  return data;
}

export type StreamEventHandler = (
  eventName: string,
  data: Record<string, unknown>,
  eventId?: string,
) => void;

export async function streamRequest(
  path: string,
  token: string,
  body: unknown,
  onEvent: StreamEventHandler,
): Promise<void> {
  const response = await apiFetch(path, {
    method: "POST",
    token,
    headers: {
      Accept: "text/event-stream",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(
      (data as { detail?: string; message?: string } | null)?.detail ??
        (data as { detail?: string; message?: string } | null)?.message ??
        `Request failed (${response.status})`,
    );
  }
  await consumeEventStream(response, onEvent);
}

export async function streamGetRequest(
  path: string,
  token: string,
  onEvent: StreamEventHandler,
  {
    lastEventId,
    signal,
  }: { lastEventId?: string; signal?: AbortSignal } = {},
): Promise<void> {
  const headers = new Headers({
    Accept: "text/event-stream",
  });
  if (lastEventId) {
    headers.set("Last-Event-ID", lastEventId);
  }

  const response = await apiFetch(path, {
    method: "GET",
    token,
    headers,
    signal,
  });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const error = new Error(
      (data as { detail?: string; message?: string } | null)?.detail ??
        (data as { detail?: string; message?: string } | null)?.message ??
        `Request failed (${response.status})`,
    ) as Error & { status?: number };
    error.status = response.status;
    throw error;
  }
  await consumeEventStream(response, onEvent);
}

async function consumeEventStream(
  response: Response,
  onEvent: StreamEventHandler,
): Promise<void> {
  if (!response.body) {
    throw new Error("This browser cannot read the server's event stream.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done });
    buffer = buffer.replace(/\r\n/g, "\n");

    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const frame = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      const eventName =
        frame
          .split("\n")
          .find((line) => line.startsWith("event:"))
          ?.slice(6)
          .trim() ?? "message";
      const eventId = frame
        .split("\n")
        .find((line) => line.startsWith("id:"))
        ?.slice(3)
        .trim();
      const data = frame
        .split("\n")
        .filter((line) => line.startsWith("data:"))
        .map((line) => line.slice(5).trimStart())
        .join("\n");
      if (data) {
        onEvent(eventName, JSON.parse(data), eventId);
      }
      boundary = buffer.indexOf("\n\n");
    }

    if (done) {
      break;
    }
  }
}
