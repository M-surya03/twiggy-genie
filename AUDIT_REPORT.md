# Twiggy Project Audit Report

Audit date: 2026-12-29

## Executive summary

Twiggy has a useful FastAPI/MCP/LangGraph foundation and substantial test coverage.
The highest-risk production gap was process-local LangGraph state: restart or
multiple workers could lose pending order confirmations and conversation
constraints. The production lifespan now installs a PostgreSQL-backed
LangGraph checkpointer when `DATABASE_URL` is PostgreSQL; SQLite/test
deployments continue to use the in-memory checkpointer.

The security review found no verified exploitable vulnerability in the
reviewed application changes. Existing guardrails, per-user MCP authorization,
confirmation binding, and sequential confirmation replay protections are
well represented in tests.

## Findings

| Severity | File | Problem | Evidence / impact | Recommended status |
| --- | --- | --- | --- | --- |
| High | `src/twiggy/agent/graph.py`, `src/twiggy/main.py` | Agent state was process-local. | `MemorySaver` lost pending confirmation, selections, and constraints on restart or worker isolation. | Fixed: PostgreSQL checkpointer in production, memory checkpointer for test/non-PostgreSQL environments. |
| Medium | `src/twiggy/routes/voice_routes.py` | Profile refresh handled city/diet but not budget/allergens. | Stale constraints could coexist with changed profile values. | In progress: refresh all profile-derived constraints. |
| Medium | `src/twiggy/routes/voice_routes.py`, `src/twiggy/agent/nodes.py` | Persisted conversation history was not loaded into the agent graph. | `/voice/history` worked, but LangGraph did not receive prior user/assistant turns. | In progress: load bounded history for context. |
| Medium | `src/twiggy/routes/voice_routes.py`, `src/twiggy/mcp_server.py` | Async request paths perform blocking SQL work. | Database operations can block the ASGI event loop and reduce concurrency. | Pending: move blocking work to thread offload or async SQLAlchemy. |
| Medium | `src/twiggy/routes/voice_routes.py` | Chat history persistence failures are swallowed. | A turn can be reported as successful while persistence silently fails. | Pending: retry or return an explicit persistence warning. |
| Medium | `tests/test_duplicate_orders.py`, `tests/test_voice_stream.py` | Concurrent confirmation and restart recovery coverage is incomplete. | Race behavior and durable state restoration are not established. | Pending: add concurrent placement and process-restart tests. |
| Low | `src/twiggy/services/history.py` | Shared conversation history has no expiry or revocation policy. | Public share codes remain valid indefinitely until data is deleted. | Consider explicit expiry/revoke controls before public deployment. |

## Verified working areas

- Typed MCP tools and bearer-token authentication are covered in
  `tests/test_mcp.py`.
- Guardrails, untrusted restaurant text boundaries, diet/allergen checks,
  confirmation security, and order lifecycle are covered in backend tests.
- Sequential confirmation reuse is rejected in
  `src/twiggy/services/orders.py` and tested in
  `tests/test_duplicate_orders.py`.
- Full backend suite before this audit update: 194 passed, 1 skipped.
- Frontend test/build checks were passing before this audit update.
- Alembic migration chain has a single head:
  `6b41d7a2f8c3`.

## Frontend integration review

| Area | Result |
| --- | --- |
| Authentication | Login and signup now both call the implemented `/auth/login` and `/auth/signup` APIs. |
| Preferences | Profile city, diet, budget, address, and allergen edits call `PATCH /auth/profile`; top-bar changes update session state. |
| Catalog | Explore and Genie dish rows use `/catalog/search` and MCP-backed agent search results. |
| Cart | Add, quantity update, remove, retrieve, and cart refresh call the implemented `/cart` endpoints. |
| Orders | Preview, place, history, detail, cancellation, and status refresh call implemented `/orders` endpoints. |
| Conversations | History load/delete/share and public read-only rendering use `/voice/*` endpoints. |
| Groups | Create and public shared-group pages call implemented `/groups` APIs. |
| Streaming | Chat SSE handling consumes tool, cart, order, token, done, and error events. |

The frontend no longer keeps inert Attach, More, or Explore-nearby controls.

## Required deployment step

Apply database migrations before starting a PostgreSQL deployment:

```bash
alembic upgrade head
```

The application now expects LangGraph checkpoint tables to exist in the same
PostgreSQL database. `AsyncPostgresSaver.setup()` creates them during startup.
