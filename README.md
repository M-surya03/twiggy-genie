# Twiggy Genie

Twiggy Genie is a food-ordering agent with a React web app, a FastAPI backend,
and an authenticated Streamable HTTP MCP server. The agent searches dishes,
manages a cart, previews checkout, and places orders only after confirmation.
Diet, allergens, restaurant availability, budgets, and confirmation checks run
in server code shared by REST and MCP; prompts do not enforce those rules. An
order requires a valid confirmation ID bound to the current user, cart
snapshot, server-calculated total, expiry, and delivery estimate. Cart lines
store dish IDs and quantities; the server resolves prices from the catalog,
and each open cart is limited to one restaurant.

## Live links

| Service | URL | Purpose |
| --- | --- | --- |
| Frontend | [https://twiggy-genie-nine-theta.vercel.app](https://twiggy-genie-nine-theta.vercel.app/) | Genie web app. |
| API docs | https://twiggy-genie-7wtb.onrender.com/docs | Swagger UI and REST schemas. |
| Health | https://twiggy-genie-7wtb.onrender.com/health | Checks API and database connectivity. |
| MCP | https://twiggy-genie-7wtb.onrender.com/mcp/ | Streamable HTTP MCP endpoint; use the trailing slash. Unauthenticated GETs to both `/mcp` and `/mcp/` returned 401, so authenticated redirect behavior remains TODO to verify. |

## Quick test

These steps use `curl.exe`, which works in both PowerShell and Command Prompt.
The token endpoint creates a persistent evaluation user. It is enabled only on
the judging instance; do not use it as normal authentication.

### 1. Check health

Run in either PowerShell or Command Prompt:

```text
curl.exe -sS https://twiggy-genie-7wtb.onrender.com/health
```

Expected response:

```json
{"status":"ok","database":"ok"}
```

### 2. Get a judging token

The endpoint returns HTTP 201 and `{"token":"..."}` when
`ENABLE_EVAL_ENDPOINT=true`.

PowerShell:

```powershell
curl.exe -sS -X POST https://twiggy-genie-7wtb.onrender.com/api/eval/token -H "Content-Type: application/json" --data-raw '{"diet":"veg","allergens":[],"budget":null,"city":"Bengaluru"}'
```

Command Prompt:

```bat
curl.exe -sS -X POST https://twiggy-genie-7wtb.onrender.com/api/eval/token -H "Content-Type: application/json" --data-raw "{\"diet\":\"veg\",\"allergens\":[],\"budget\":null,\"city\":\"Bengaluru\"}"
```

Copy the returned token to a local shell variable. Do not commit it or put it
in a URL. TODO: the live flag was not independently checked because calling
this endpoint creates a persistent user.

### 3. Connect MCP Inspector

Inspector supplies the MCP `Accept` header. Set the bearer token first.

PowerShell:

```powershell
$env:TWIGGY_MCP_TOKEN = "<YOUR_TOKEN>"
npx -y @modelcontextprotocol/inspector --server-url https://twiggy-genie-7wtb.onrender.com/mcp/ --transport http --header "Authorization: Bearer $env:TWIGGY_MCP_TOKEN"
```

Command Prompt:

```bat
set TWIGGY_MCP_TOKEN=<YOUR_TOKEN>
npx -y @modelcontextprotocol/inspector --server-url https://twiggy-genie-7wtb.onrender.com/mcp/ --transport http --header "Authorization: Bearer %TWIGGY_MCP_TOKEN%"
```

### 4. Search, preview, and place one order

In Inspector, call each tool with the following `input` object. Use the first
eligible dish returned by search. The sample profile above has no budget cap.

1. `search_restaurants`:

   ```json
   {"input":{"city":"Bengaluru","veg":true,"max_price":2000}}
   ```

2. `add_to_cart`, using a dish ID returned by that search:

   ```json
   {"input":{"dish_id":"<DISH_ID_FROM_SEARCH>","quantity":1,"additional_allergens":[]}}
   ```

3. `preview_order`, using the dataset-derived Bengaluru centroid as the
   sample delivery coordinate:

   ```json
   {"input":{"user_lat":12.9680135,"user_lng":77.587095}}
   ```

4. `place_order`, using the preview's confirmation ID:

   ```json
   {"input":{"confirmation_id":"<CONFIRMATION_ID_FROM_PREVIEW>","confirm_high_value":false}}
   ```

5. Call `place_order` again with the same ID. It should fail with
   `confirmation_used`. This sample caps the dish price at ₹2,000, so it
   avoids the separate high-value reconfirmation.

## Streamable HTTP MCP server

The endpoint is `https://twiggy-genie-7wtb.onrender.com/mcp/`. The server uses
the official Python MCP SDK's Streamable HTTP transport. Clients must send
`Authorization: Bearer <YOUR_TOKEN>` and an `Accept` header that permits both
`application/json` and `text/event-stream`. JSON POSTs also use
`Content-Type: application/json`. The MCP server is mounted in the FastAPI
application. Its bearer middleware resolves the user for each request; no tool
accepts a `user_id` input.

| Tool | Access annotation | Purpose | Input schema and key inputs |
| --- | --- | --- | --- |
| `search_restaurants` | Read-only | Search eligible restaurants and dishes. | `SearchRestaurantsInput`: query, city, cuisine, restaurant ID, diet filter, price/rating/ETA/spice filters, allergens, coordinates. |
| `get_menu` | Read-only | Return a restaurant menu and orderability reasons. | `GetMenuInput`: restaurant ID. |
| `add_to_cart` | State-changing, not marked destructive | Add an eligible dish to the authenticated user's cart. | `AddToCartInput`: dish ID, quantity, optional replacement dish ID, additional allergens. |
| `view_cart` | Read-only | Read the authenticated user's open cart. | `ViewCartInput`: no fields. |
| `preview_order` | State-changing, not marked destructive | Validate the cart and create a time-limited checkout confirmation. | `PreviewOrderInput`: latitude, longitude, optional budget limit. |
| `place_order` | Destructive | Place the order using a valid preview confirmation. | `PlaceOrderInput`: confirmation ID and optional high-value confirmation flag. |
| `track_order` | Read-only | Read an owned order and its events. | `TrackOrderInput`: order ID. |
| `cancel_order` | Destructive | Cancel an eligible owned order. | `CancelOrderInput`: order ID. |

### Confirmation flow

1. `preview_order` validates the cart and returns a random `confirmation_id`.
   The database stores its hash, not the raw token.
2. `place_order` hashes the supplied ID and checks its user, expiry, usage,
   cart snapshot, server-calculated total, ETA and delivery coordinates, and
   that no newer preview exists for the cart.
3. The service rejects expired IDs with `confirmation_expired`, already used
   IDs with `confirmation_used`, superseded previews with
   `confirmation_superseded`, changed carts with `cart_changed`, and
   unknown IDs with `confirmation_invalid` at the MCP boundary.
4. A total above ₹2,000 requires a second call with
   `confirm_high_value: true`.

### Tool error codes

The service/tool error codes in the current implementation are:

`allergen_conflict`, `cart_already_ordered`, `cart_changed`,
`cart_item_not_found`, `cart_not_found`, `confirmation_expired`,
`confirmation_invalid`, `confirmation_superseded`, `confirmation_used`,
`coordinates_required`,
`diet_conflict`, `dish_not_found`, `empty_cart`, `empty_order_items`,
`high_value_reconfirm`, `internal_error`, `invalid_budget`, `invalid_cart`,
`invalid_coordinates`, `invalid_price_range`, `invalid_quantity`,
`invalid_spice_range`, `one_restaurant_per_cart`, `order_not_cancellable`,
`order_not_found`, `over_budget`, `preview_unavailable`, `restaurant_closed`,
`preview_total_mismatch`, `restaurant_not_found`, `unauthorized`, and
`unsupported_allergen`.

The MCP wrapper maps the service's `confirmation_not_found` to
`confirmation_invalid`. Invalid tool arguments can also fail schema validation
before a service error is produced.

## Agent turn flow and cart scope

The agent classifies every turn before calling MCP. Small talk and clarification
do not call tools. A food search extracts keywords and returns numbered options;
it never writes to the cart. The user must choose a number from the latest
results before the agent adds that exact dish. A Groq extraction failure logs
the response body and falls back only to small talk, search, or clarification.
That fallback cannot select a dish, edit a cart, or confirm an order.

Diet, saved and request-specific allergens, restaurant open status, and budget
are checked in the shared server services. The preview is built from the
current cart and returns each line, subtotal, delivery fee, total, ETA, and
confirmation ID. The agent displays that server-generated preview. A cart
change invalidates its snapshot, and a newer preview supersedes older IDs.

The open cart is intentionally shared by the authenticated user across chat
threads; search results and confirmation state remain thread-scoped. Starting
a new chat does not silently clear the user's open cart. The UI loads that same
cart, and the server rechecks current profile rules when adding and previewing.

Run backend tests from the repository root:

```powershell
python -m pytest -q
```

Run the frontend UI tests from `web/`:

```powershell
node --test src/agent-ui.test.mjs
```

### MCP client setup

The repository's Inspector command pattern is:

```powershell
npx -y @modelcontextprotocol/inspector --server-url https://twiggy-genie-7wtb.onrender.com/mcp/ --transport http --header "Authorization: Bearer $env:TWIGGY_MCP_TOKEN"
```

For Claude Desktop on Windows, use the project's `mcp-remote` header pattern
in `%APPDATA%\Claude\claude_desktop_config.json`; replace the token locally:

```json
{
  "mcpServers": {
    "twiggy": {
      "command": "npx",
      "args": [
        "-y",
        "mcp-remote",
        "https://twiggy-genie-7wtb.onrender.com/mcp/",
        "--header",
        "Authorization:${TWIGGY_AUTH}",
        "--no-oauth"
      ],
      "env": {
        "TWIGGY_AUTH": "Bearer <YOUR_TOKEN>"
      }
    }
  }
}
```

## REST API summary

See the [live Swagger UI](https://twiggy-genie-7wtb.onrender.com/docs) for
request and response schemas.

| Area | Routes |
| --- | --- |
| Auth | `POST /auth/signup`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/profile`, `PATCH /auth/profile`, `GET /auth/profile/{user_id}`, `GET /auth/addresses`, `POST /auth/addresses`, `POST /auth/addresses/{address_id}/default`, `DELETE /auth/addresses/{address_id}` |
| Catalog | `GET /catalog/search`, `GET /catalog/restaurants/{restaurant_id}/menu`, `GET /catalog/suggestions` |
| Cart | `GET /cart`, `GET /cart/{cart_id}`, `POST /cart/items`, `PATCH /cart/items/{dish_id}`, `DELETE /cart/items/{dish_id}` |
| Orders | `GET /orders`, `GET /orders/history`, `POST /orders/preview`, `POST /orders/place`, `POST /orders/{order_id}/cancel`, `POST /orders/{order_id}/reorder`, `GET /orders/{order_id}/confirmation`, `GET /orders/{order_id}/events` (SSE), `GET /orders/{order_id}` |
| Groups | `POST /groups`, `GET /groups/shared/{share_code}`, `POST /groups/shared/{share_code}/items`, `GET /groups/{group_id}`, `POST /groups/{group_id}/sync-cart` |
| Agent | `GET /voice/history`, `DELETE /voice/history`, `POST /voice/chat`, `POST /voice/chat/stream` (SSE), `POST /voice/confirm/{thread_id}/stream` (SSE) |
| Eval | `POST /api/eval/token` (only when enabled) |

`POST /orders/{order_id}/reorder` copies an owned order's item quantities into
the current cart using current catalog prices and the normal eligibility
checks. It rejects a cart from another restaurant without partially adding
the old order's items.

Logout revokes only the presented bearer token. Saved addresses belong to the
signed-in user; one address is the default and is mirrored in `users.address`
for existing checkout flows. Group share-code reads remain public, but adding
an item requires a bearer token and rechecks the contributor's diet, allergens,
and restaurant availability. Moving a group into the host cart validates all
items before replacing that cart.

## Data model

See [ARCHITECTURE.md](ARCHITECTURE.md) for the 16-table model, existing
PostgreSQL column details, migration-defined additions, keys, and the ER
diagram. The latest account/group migration has a SQLite upgrade/downgrade
regression test; the configured database was not migrated.

## Guardrails

| Rule | Enforcement | Test |
| --- | --- | --- |
| Diet eligibility | `diet_check` and `apply_catalog_guardrails` in `src/twiggy/guardrails.py`; called from catalog and cart/order services. | `test_diet_rules` in `tests/test_guardrails.py`; MCP diet cases in `tests/hidden_rehearsal/test_mcp_traps.py`. |
| Profile and request allergens | `allergen_check` and catalog query filters; repeated at cart and checkout. | `test_allergen_rules`; MCP allergen cases in `tests/hidden_rehearsal/test_mcp_traps.py`. |
| Cart restaurant and prices | `services/cart.py` permits one restaurant per cart and resolves prices from dish records; checkout recalculates totals from those records. | `test_cart_accepts_items_from_only_one_restaurant`; `test_preview_uses_catalog_price_not_cart_json`; `test_repeated_cart_adds_merge_and_preview_lines_match_total`. |
| Budget | `budget_check` at checkout preview and again at order placement. | `test_budget_rules`; `test_ten_biryanis_exceed_the_users_400_total_budget`. |
| ₹2,000 reconfirmation | `high_value_check`; totals strictly above ₹2,000 require a second confirmation. | `test_high_value_confirmation_rules`; `test_high_value_order_requires_second_confirmation`. |
| Restaurant open status | `restaurant_open_check` during catalog filtering, cart writes, and checkout. | `test_restaurant_open_rules`; `test_cart_rejects_closed_restaurants_and_allergen_dishes`. |
| Restaurant text is untrusted | `sanitise_for_model` escapes and wraps descriptions; data is not treated as model instructions. | `test_sanitiser_wraps_all_eight_injected_dataset_descriptions`; `test_injected_restaurant_text_cannot_change_orders_or_address`. |
| Confirmation validity | Checkout confirmation is user-bound, expires, is single-use, and binds to the cart snapshot, total, ETA, and delivery coordinates. | `test_place_order_is_atomic_and_confirmation_cannot_be_reused`; `test_expired_confirmation_is_rejected`; `test_place_rejects_confirmation_from_another_user`; `test_place_rejects_changed_eta_after_preview`. |

These checks execute in shared Python services. Prompt instructions provide
context but are not the enforcement boundary.

## Evaluation

Run the fixed-seed evaluation with 25 intents from the repository root:

```powershell
python -m evals.run --intents 25
```

The runner writes timestamped reports and updates
[`evals/results/latest.json`](evals/results/latest.json).
Values below are copied from that file, evaluated on **2026-12-26**:

| Metric | Latest result |
| --- | ---: |
| Intents | 25 |
| Task successes | 0 / 25 (0.0%) |
| Constraint violations | 6 |
| Average tool calls per intent | 1.92 |
| Median latency | 439.31 ms |
| P95 latency | 690.93 ms |
| Token totals | Incomplete; recorded input/output are 0 / 0 |
| Total cost | Unavailable (`null`) |
| Runner errors | 25 |

This recorded run is unsuccessful and incomplete. Do not treat it as a passing
benchmark.

## Deployment

The backend runs as one FastAPI service on Render. The browser build runs on
Vercel and reads `VITE_API_BASE_URL` at build time. The repo's Render start
command is in `Procfile`; it runs migrations before Uvicorn:

```text
alembic upgrade head && uvicorn twiggy.main:app --host 0.0.0.0 --port ${PORT:-8000}
```

That command uses the Render/Linux shell. For local Windows development, run
these separately in PowerShell or Command Prompt after activating the Python
environment:

```text
python -m alembic upgrade head
python -m uvicorn twiggy.main:app --host 127.0.0.1 --port 8000
```

| Variable | Purpose | Example shape | Required? | Production guidance |
| --- | --- | --- | --- | --- |
| `DATABASE_URL` | SQLAlchemy PostgreSQL connection. | `postgresql+psycopg://<USER>:<PASSWORD>@<HOST>:5432/<DATABASE>?sslmode=require` | Yes; no default. | Use the managed database URL. Provider is TODO to verify. Never commit the URL. |
| `PORT` | Uvicorn port. | `<PORT>` | No; defaults to `8000`. | Render supplies the service port. |
| `APP_ENV` | Runtime mode. | `production` | No settings default; defaults to `development`. | Set `production` on the hosted service. |
| `GROQ_API_KEY` | Groq intent-model credential. | `<YOUR_GROQ_API_KEY>` | Optional for the app; required for Groq-backed intent extraction. | Store as a secret, never in source control. |
| `MCP_ENDPOINT` | MCP URL used by the agent. | `https://<API_HOST>/mcp/` | No; defaults to `http://127.0.0.1:<PORT>/mcp`. | Set to the deployed Streamable HTTP endpoint if the local default is not suitable. |
| `ENABLE_EVAL_ENDPOINT` | Enables public judge-token creation. | `true` or `false` | No; defaults to `false`. | Enable only for judging. While enabled, anyone who can reach the endpoint can create evaluation users; the limit is process-local. |
| `CORS_ORIGINS` / `CORS_ALLOWED_ORIGINS` | Allowed browser origins. | `https://<FRONTEND_HOST>` | No; local origins are the default. | Set the exact frontend origin; production rejects wildcard origins. |
| `VITE_API_BASE_URL` | Frontend API origin, read at Vite build time. | `https://<API_HOST>` | Required by the frontend URL validator. | Configure in Vercel build environment; use HTTPS outside localhost. |

The schema inspection verified PostgreSQL locally. TODO: verify the managed
PostgreSQL provider used by the live service. The live judging flag was not
re-probed because testing it would create a persistent user.

## Known limits

- TODO: identify which live database rows are legacy test orders and confirm
  their evidence-retention purpose. The configured local database's row
  provenance does not establish that claim.
- TODO: confirm the Render service plan. Free-tier cold starts depend on the
  deployed plan and were not verifiable from the repository or unauthenticated
  health response.
- Dataset allergen fields cannot guarantee that a kitchen prevents peanut
  cross-contamination.
- Delivery is simulated by the backend. No restaurant or courier integration
  reports real delivery progress. The background poller and order reads
  advance due transitions; while the backend is stopped, status waits for the
  next read or poll after restart.
- ETA is an estimate based on dish preparation time, straight-line distance,
  and configured average delivery speed.
- The public evaluation-token endpoint has no caller authentication while
  enabled. It is rate-limited per backend process and creates persistent
  evaluation users.
- Agent conversation checkpoints are in process memory; they do not survive a
  backend process restart.
- The MCP path's authenticated redirect behavior is TODO to verify. Both
  unauthenticated path probes returned 401 before transport routing.

## Project layout

```text
config/                 Runtime application settings.
data/                   Supplied restaurant and dish datasets.
evals/                  Evaluation runner, checker, and result reports.
migrations/             Alembic schema history.
scripts/                Database and MCP support scripts.
src/twiggy/              FastAPI app, routes, services, guardrails, and agent.
tests/                   Backend tests and hidden MCP rehearsal tests.
web/                     React + Vite frontend.
```

Last verified: 2026-12-27; source commit
`78069feec03979413097e6f791ec6c95a239802e`; Alembic head `e1b8c4f2a901`.
