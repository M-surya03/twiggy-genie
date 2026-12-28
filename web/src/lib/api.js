let authToken = null;

export function setAuthToken(token) {
  authToken = token;
}

export async function api(path, options = {}) {
  const baseUrl = import.meta.env.VITE_API_BASE_URL;
  if (!baseUrl) throw new Error("Set VITE_API_BASE_URL in the frontend environment.");
  const headers = { Accept: "application/json", ...(options.headers || {}) };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (authToken) headers.Authorization = `Bearer ${authToken}`;

  let response;
  try {
    response = await fetch(`${baseUrl}${path}`, { ...options, headers });
  } catch {
    throw new Error("Can't reach Twiggy right now. Check your connection.");
  }

  if (response.status === 204) return null;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401) {
      window.dispatchEvent(new Event("twiggy:unauthorized"));
      const error = new Error("Please sign in again.");
      error.status = 401;
      throw error;
    }
    throw new Error(data?.detail || data?.message || "Something went wrong. Please try again.");
  }
  return data;
}
