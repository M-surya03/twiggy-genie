# Architecture

## Component and request flow

```text
 React + Vite browser
       | REST / SSE (bearer token)
       v
 FastAPI routes -------------------------------> PostgreSQL
       |                                              ^
       v                                              |
 Commerce services -> shared guardrails -> SQLAlchemy+
       ^
       | same service functions
 Authenticated MCP tools at /mcp
       ^
       | Streamable HTTP with the user's bearer token
 LangGraph agent <--- /voice routes <--- browser

 Order simulator -> order_events table -> authenticated order SSE -> browser
```

The REST API, MCP server, and agent are hosted by the same FastAPI application.
The agent invokes MCP over HTTP rather than calling services directly. Both
REST and MCP reach the same service functions, which keeps authorization,
commerce state changes, and guardrail enforcement on the server side.

## Backend responsibilities

| Component | Responsibility |
| --- | --- |
| `settings.py` | Reads runtime configuration from environment variables. |
| `app_config.py` and `config/app.yaml` | Loads validated application constants: ETA speed, simulator and event polling intervals, confirmation lifetime, model choices, and model prices. |
| `db.py`, `models.py`, `migrations/` | SQLAlchemy sessions and models, PostgreSQL connectivity, and schema history. |
| `schemas.py` | Pydantic API input and output validation. |
| `auth.py` | Argon2 password hashing, random bearer-token issuance, SHA-256 token lookup, owner identity resolution, and login rate limiting. |
| `routes/` | HTTP input/output, authentication dependencies, and SSE transport. Commerce logic is delegated to services. |
| `services/catalog.py` | Catalog query, filtering, menu, and `can_order` results. |
| `services/cart.py` | Owner-scoped cart reads/writes, single-restaurant enforcement, and pre-write checks. |
| `services/orders.py` | Preview snapshots, confirmation validation, order creation, cancellation, order events, and owner-scoped order queries. |
| `services/groups.py` | Owner-scoped lookup of an existing group. |
| `guardrails.py` | Shared diet, allergen, restaurant availability, budget, high-value, ETA, and untrusted-text rules. |
| `mcp_server.py` | Typed MCP inputs/outputs, bearer middleware, annotations, and calls into the shared services. |
| `agent/` | LangGraph state, intent/slot handling, MCP client calls, confirmation interrupt, and response generation. |
| `simulator.py` | Idempotent timed order-status transitions with persisted `order_events`. |
| `seed.py` and `data/` | Loads the supplied restaurant and dish dataset into the database. |
| `evals/` | Fixed-seed evaluation runner, database-backed constraint checks, and result reports. |
| `tests/hidden_rehearsal/` | Direct MCP-over-HTTP tests of judge-style safety traps. |

## One order, end to end

1. A user signs up and logs in. Argon2 hashes protect passwords; the login
   response contains a random bearer token while PostgreSQL stores only its
   SHA-256 hash. REST dependencies and MCP middleware resolve that token to
   the owner.
2. The user searches or reads a menu. Catalog service queries exclude dishes
   that violate the authenticated profile's diet/allergens or whose
   restaurant is closed. Menu responses additionally explain excluded items.
3. `add_to_cart` uses the cart service, which checks the dish and restaurant
   before writing and enforces a one-restaurant cart.
4. Preview totals the cart, applies its request budget, computes ETA, and
   creates a short-lived confirmation bound to the user, cart snapshot,
   total, and expiry. A total above ₹2,000 requires an additional confirmation.
5. The agent pauses at its LangGraph confirmation interrupt and shows the
   preview. Only an explicit yes tied to the current confirmation ID proceeds.
   The browser's confirmation endpoint sends the ID, not an order instruction
   or replacement user ID.
6. The order service rechecks ownership, expiry, unused status, confirmation
   binding, and the unchanged cart snapshot. In one transaction it consumes
   the confirmation and writes the order and its initial `PLACED` event.
7. The simulator persists later status transitions. The authenticated SSE
   endpoint replays `order_events` after `Last-Event-ID`, polls for new rows,
   and closes on `DELIVERED` or `CANCELLED`.

## Guardrail placement

- **Search/menu:** catalog filtering uses the shared rules before excluded
  search results leave the service; menus return orderability and reasons.
- **Cart writes:** add/update paths validate diet, allergens, restaurant
  availability, and ownership before mutation.
- **Preview/place:** preview enforces the request budget and high-value
  reconfirmation; place checks the confirmation and cart snapshot and will not
  consume a confirmation twice.
- **REST and MCP:** routes and tools both call the same commerce services.
  MCP does not accept a `user_id`; its authenticated request context supplies
  the user. Errors are stable service/tool errors rather than stack traces.
- **Agent:** restaurant text is data in explicitly untrusted fields/tags, and
  the agent's action node has no order-placement call. Placement is reachable
  only after the confirmation interrupt resolves.

## Browser and operations

The React + Vite application uses authenticated REST/fetch streaming. Browser
tokens stay in memory and are sent in authorization headers. The backend
mounts MCP at `/mcp`; `MCP_ENDPOINT` lets the agent connect to that HTTP
transport. `CORS_ALLOWED_ORIGINS` controls browser origins.

The order simulator and conversation checkpointer are in-process. Status is
persisted in PostgreSQL, but graph conversation state is lost when its process
restarts. The order-event stream reads persisted state, so it can replay events
after a browser reconnect.

