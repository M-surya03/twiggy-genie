import assert from "node:assert/strict";
import { describe, it } from "node:test";

describe("web/src/lib/api.ts", () => {
  it("throws on import when VITE_API_BASE_URL is unset", async () => {
    const previous = process.env.VITE_API_BASE_URL;
    delete process.env.VITE_API_BASE_URL;
    try {
      await assert.rejects(
        () => import(`./api.ts?unset=${Date.now()}`),
        /VITE_API_BASE_URL is required/,
      );
    } finally {
      if (previous !== undefined) {
        process.env.VITE_API_BASE_URL = previous;
      }
    }
  });

  it("throws on non-HTTPS non-localhost URL", async () => {
    const previous = process.env.VITE_API_BASE_URL;
    process.env.VITE_API_BASE_URL = "http://twiggy.example.com";
    try {
      await assert.rejects(
        () => import(`./api.ts?insecure=${Date.now()}`),
        /must start with https:\/\//,
      );
    } finally {
      if (previous !== undefined) {
        process.env.VITE_API_BASE_URL = previous;
      } else {
        delete process.env.VITE_API_BASE_URL;
      }
    }
  });

  it("strips trailing slashes and calls the full URL with JSON headers", async () => {
    const previous = process.env.VITE_API_BASE_URL;
    const originalFetch = globalThis.fetch;
    const calls = [];
    process.env.VITE_API_BASE_URL = "https://twiggy-genie-7wtb.onrender.com///";
    globalThis.fetch = async (url, init) => {
      calls.push({ url, init });
      return new Response(JSON.stringify({ status: "ok" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    };

    try {
      const api = await import(`./api.ts?valid=${Date.now()}`);
      assert.equal(api.API_BASE_URL, "https://twiggy-genie-7wtb.onrender.com");

      await api.apiFetch("/api/health");
      assert.equal(calls.length, 1);
      assert.equal(
        calls[0].url,
        "https://twiggy-genie-7wtb.onrender.com/api/health",
      );
      assert.equal(new Headers(calls[0].init.headers).get("Accept"), "application/json");

      // Network failure returns friendly message without the URL
      globalThis.fetch = async () => {
        throw new TypeError("Failed to fetch https://twiggy-genie-7wtb.onrender.com/api/health");
      };
      await assert.rejects(
        () => api.apiFetch("/api/health"),
        (err) => {
          assert.equal(
            err.message,
            "Can't reach the Twiggy server. Check your connection and try again.",
          );
          assert.equal(err.message.includes("onrender.com"), false);
          return true;
        },
      );
    } finally {
      globalThis.fetch = originalFetch;
      if (previous !== undefined) {
        process.env.VITE_API_BASE_URL = previous;
      } else {
        delete process.env.VITE_API_BASE_URL;
      }
    }
  });
});
