# Decisions

Dates below record when the decisions were consolidated from the current
source tree, not when each feature was originally implemented. This workspace
has no `.git` metadata, so historical commit dates and a commit-by-commit
comparison are unavailable.

- **[2026-12-26] Runtime and database:** Target Python 3.11 and PostgreSQL 19;
  Compose persists local data in a named volume. A local PostgreSQL service
  was chosen over SQLite so development exercises the production database.
- **[2026-12-26] Dataset and client:** Preserve supplied dataset IDs and seed
  the catalog into PostgreSQL; use React + Vite for the browser client rather
  than introducing another frontend framework.
- **[2026-12-26] Password storage:** Use Argon2 password hashes and never
  persist plaintext passwords; this rejects reversible or plaintext storage.
- **[2026-12-26] Bearer tokens:** Generate tokens from 32 random bytes, return
  them only on issuance, and persist SHA-256 hashes rather than reusable raw
  tokens.
- **[2026-12-26] Login limiting:** Keep a per-client-address sliding window in
  process memory. This avoids a new cache dependency; it is not shared across
  multiple server instances.
- **[2026-12-26] Guardrail boundary:** Keep diet, allergen, restaurant,
  budget, high-value, ETA, and untrusted-text rules in `guardrails.py` and
  reuse them from services. This rejects separate REST/MCP/agent rule copies.
- **[2026-12-26] Catalog safety:** Apply catalog eligibility filters before
  search results leave the service; menu reads also explain excluded dishes
  instead of hiding their reason.
- **[2026-12-26] Checkout integrity:** Bind a short-lived confirmation to the
  user, cart snapshot, total, and expiry. Consume it and write the order plus
  first event in one database transaction; reject changed carts and replay.
- **[2026-12-26] High-value checkout:** Treat totals strictly above ₹2,000 as
  requiring a second confirmation; an exact ₹2,000 total does not trigger it.
- **[2026-12-26] Delivery lifecycle:** Simulate status changes and persist each
  transition as an order event. This keeps the project runnable without a
  restaurant/courier integration; it is not represented as live delivery.
- **[2026-12-26] MCP transport and identity:** Mount the official Python MCP
  Streamable HTTP server on the FastAPI app and authenticate every request
  with the same bearer token. Resolve the caller from request context rather
  than accepting a tool-supplied user ID.
- **[2026-12-26] MCP service reuse:** Have tools call REST's commerce service
  functions rather than implement separate tool-side order logic.
- **[2026-12-26] Untrusted catalog text:** Expose restaurant and dish strings
  only in `*_untrusted` fields and tagged prompt data; do not promote dataset
  text into system instructions.
- **[2026-12-26] Agent confirmation:** Use a LangGraph interrupt and require an
  explicit yes tied to the current confirmation ID before order placement.
  The action node never calls `place_order`.
- **[2026-12-26] Agent state:** Use LangGraph's in-memory checkpointer for
  conversation continuity without adding a Redis dependency. The trade-off is
  that threads do not survive a process restart or span instances.
- **[2026-12-26] Browser credentials:** Keep the bearer token in browser
  memory and send it in authorization headers; reject URL-based token
  transport and persistent browser storage.
- **[2026-12-26] Browser tracking:** Use authenticated `fetch` streaming
  instead of native `EventSource`, so the token can remain in headers.
- **[2026-12-26] Order tracking:** Replay persisted events with
  `Last-Event-ID` and poll the event table at the configured interval. This
  avoids a second in-memory event bus; a broker/pub-sub service was not added.
- **[2026-12-26] Evaluation reproducibility:** Select cases with a fixed
  `random.Random(42)` seed and verify diet, allergen, and total constraints
  against persisted cart/order state instead of trusting model self-report.
- **[2026-12-26] Hidden rehearsal:** Exercise MCP over loopback HTTP and assert
  server-side persisted state. Direct service tests alone were rejected for
  these cases because they would skip MCP authentication and serialization.
- **[2026-12-26] Judge endpoint:** Keep `/api/eval/token` disabled by default.
  For the judge deployment, explicitly enable it with
  `APP_ENV=production` and `ENABLE_EVAL_ENDPOINT=true`, with a process-local
  per-address rate limit; the endpoint can create persistent test users.
- **[2026-12-26] Deployment topology:** Host REST, MCP, and agent together as
  one backend service and use a managed PostgreSQL database. This avoids
  duplicating auth/guardrail configuration across separately deployed
  services.

## Deferred features

These features are not present in the current code and are not described as
implemented: speech transcription/text-to-speech, weather-based ranking,
preference memory, and shared group ordering. The current group route only
reads an existing group visible to the caller.

