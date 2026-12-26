# Twiggy

Twiggy is a food-ordering assistant with a FastAPI/PostgreSQL backend, an
authenticated Streamable HTTP MCP server, a LangGraph agent, and a React + Vite
web client. The dataset is stored in `data/` and seeded into PostgreSQL.

## Local setup

Use Python 3.11 and Docker Compose. In PowerShell, from the project root:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Edit `.env` and replace the local database password placeholder. Then:

```powershell
docker compose up -d db
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m alembic upgrade head
python -m twiggy.seed
python -m uvicorn twiggy.main:app --reload
```

The API and MCP server are then available at `http://localhost:8000`. Start
the web client in a second PowerShell window:

```powershell
Set-Location web
npm install
npm run dev
```

Run all backend tests with `python -m pytest -q`, and build the frontend with
`npm run build` from `web/`. Before deploying, run the direct MCP rehearsal:

```powershell
python -m pytest -q tests/hidden_rehearsal
```

## Configuration inventory

The backend loads these environment variables through `src/twiggy/settings.py`
and `.env`:

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | SQLAlchemy connection URL; use the `postgresql+psycopg://` driver. |
| `APP_ENV` | Runtime mode. Use `production` on a hosted deployment. |
| `GROQ_API_KEY` | Optional Groq credential for model-backed agent behavior. |
| `MCP_ENDPOINT` | Streamable HTTP MCP URL used by the agent; use the hosted API's `/mcp/` URL in production. |
| `CORS_ALLOWED_ORIGINS` | Comma-separated browser origins permitted by the API. |
| `ENABLE_EVAL_ENDPOINT` | Defaults to `false`; only `true` together with `APP_ENV=production` opens the judge token endpoint. |

The local Compose service also reads `POSTGRES_DB`, `POSTGRES_USER`,
`POSTGRES_PASSWORD`, and `POSTGRES_PORT`. `web/.env.example` documents the
Vite build-time variable `VITE_API_BASE_URL`. The hosting platform supplies
`PORT` to the backend process. The Inspector and Claude Desktop examples below
use local-only shell/config variables `TWIGGY_MCP_TOKEN` and `TWIGGY_AUTH`.

`config/app.yaml` is the only application YAML configuration file. Its keys
are `delivery_speed_kmh`, `order_status_interval_seconds`,
`order_event_poll_interval_seconds`, `confirmation_ttl_seconds`, `groq_model`,
`groq_eval_models`, `groq_prices` (each model's
`input_per_million_usd` and `output_per_million_usd`), `groq_price_source`,
and `groq_price_checked_on`. There is no `config/database.yaml` or
`config/suggestions.yaml` in the current implementation.

## REST API

Every route below requires `Authorization: Bearer <token>` except sign-up,
login, and the opt-in evaluation-token route. Protected profile, cart, order,
confirmation, and group reads are owner-scoped.

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/auth/signup` | Register an account. |
| `POST` | `/auth/login` | Authenticate and receive a bearer token once. |
| `GET` | `/auth/profile` | Read the authenticated profile. |
| `GET` | `/auth/profile/{user_id}` | Read the caller's profile by ID; other IDs return not found. |
| `PATCH` | `/auth/profile` | Update profile preferences and address. |
| `GET` | `/catalog/search` | Search restaurants and dishes with catalog filters and guardrails. |
| `GET` | `/catalog/restaurants/{restaurant_id}/menu` | Get a menu with orderability reasons. |
| `GET` | `/cart` | Read the caller's active cart. |
| `GET` | `/cart/{cart_id}` | Read an owned cart. |
| `POST` | `/cart/items` | Add a dish. |
| `PATCH` | `/cart/items/{dish_id}` | Change an item's quantity. |
| `DELETE` | `/cart/items/{dish_id}` | Remove a cart item. |
| `GET` | `/orders` | List the caller's orders. |
| `POST` | `/orders/preview` | Preview the cart and create a time-limited confirmation. |
| `POST` | `/orders/place` | Place an order using its confirmation ID. |
| `POST` | `/orders/{order_id}/cancel` | Cancel an eligible order. |
| `GET` | `/orders/{order_id}/confirmation` | Read an owned order's confirmation status. |
| `GET` | `/orders/{order_id}/events` | Stream persisted order-status events as SSE; supports `Last-Event-ID`. |
| `GET` | `/orders/{order_id}` | Read an owned order. |
| `GET` | `/groups/{group_id}` | Read a group visible to the authenticated user. |
| `POST` | `/voice/chat` | Run a text conversation turn. |
| `POST` | `/voice/chat/stream` | Stream agent/tool events and the turn result over SSE. |
| `POST` | `/voice/confirm/{thread_id}/stream` | Resume a pending confirmation with its confirmation ID. |
| `POST` | `/api/eval/token` | Create a temporary judge user and token when explicitly enabled. |

Sign-up and login use Argon2 password hashes. Login issues a 32-byte random
token; only its SHA-256 hash is persisted. Login attempts are rate-limited per
client address.

## MCP server and clients

The same authenticated MCP server is mounted on the backend at
`http://localhost:8000/mcp/`. The server exposes these eight tools:

| Tool | Annotation | Purpose |
| --- | --- | --- |
| `search_restaurants` | Read-only | Search catalog results. |
| `get_menu` | Read-only | Read a restaurant menu. |
| `add_to_cart` | Mutating | Add an eligible dish to the cart. |
| `view_cart` | Read-only | Read the caller's cart. |
| `preview_order` | Mutating | Create an order preview and confirmation. |
| `place_order` | Destructive | Place a confirmed order. |
| `track_order` | Read-only | Read order status and events. |
| `cancel_order` | Destructive | Cancel an eligible order. |

No MCP tool accepts a user ID. The bearer middleware resolves the user, and
tools call the same commerce services as REST. Dataset-sourced restaurant and
dish text is returned in `*_untrusted` fields.

To get a token for a local client, sign up and log in:

```powershell
$credentials = @{ email = "mcp-demo@example.test"; password = "replace-with-a-local-test-password" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://localhost:8000/auth/signup -ContentType application/json -Body $credentials
$login = Invoke-RestMethod -Method Post -Uri http://localhost:8000/auth/login -ContentType application/json -Body $credentials
$env:TWIGGY_MCP_TOKEN = $login.access_token
```

With Node.js installed, start MCP Inspector:

```powershell
npx -y @modelcontextprotocol/inspector --server-url http://localhost:8000/mcp/ --transport http --header "Authorization: Bearer $env:TWIGGY_MCP_TOKEN"
```

For Claude Desktop on Windows, put this in
`%APPDATA%\Claude\claude_desktop_config.json`, replace the token locally, and
restart Claude Desktop:

```json
{
  "mcpServers": {
    "twiggy": {
      "command": "npx",
      "args": [
        "-y",
        "mcp-remote",
        "http://localhost:8000/mcp/",
        "--header",
        "Authorization:${TWIGGY_AUTH}",
        "--no-oauth"
      ],
      "env": {
        "TWIGGY_AUTH": "Bearer REPLACE_WITH_TOKEN"
      }
    }
  }
}
```

Do not commit a real token or put it in a URL.

## Genie agent

The agent uses LangGraph and calls commerce tools through the authenticated
MCP client; it does not call services directly. It never places an order in
the action node. A pending preview pauses at the confirmation interrupt, and
placement requires an explicit yes tied to the preview's confirmation ID.
High-value orders require the additional confirmation.

Set `GROQ_API_KEY` to enable Groq-backed intent extraction. `config/app.yaml`
lists the selected model and the two models used by the comparison script:

```powershell
python -m evals.compare_models
```

The comparison writes `evals/results/model-comparison.json`. The configured
Groq price source is https://console.groq.com/docs/models. The profile's city
is used for restaurant location estimates when coordinates are not supplied.
Conversation checkpoints are in-process memory and are lost when the backend
process restarts.

## Judge token and evaluations

### Test-token curl

On a deployed judge instance, the following creates a fresh test user and
returns a one-time bearer token. It requires both `APP_ENV=production` and
`ENABLE_EVAL_ENDPOINT=true`:

```powershell
curl.exe -X POST http://localhost:8000/api/eval/token `
  -H "Content-Type: application/json" `
  --data-raw '{"diet":"veg","allergens":[],"budget":500,"city":"Bengaluru"}'
```

On the deployed API, replace `http://localhost:8000` with its HTTPS base URL.
The endpoint is intentionally enabled for judges on the evaluation deployment
and is rate-limited to 10 requests per minute per backend process. It creates
persistent evaluation users; disable `ENABLE_EVAL_ENDPOINT` after judging.
The normal local eval runner uses a separate per-run key and does not require
this production flag.

Run the reproducible 25-intent evaluation locally with:

```powershell
python -m evals.run --intents 25
```

It selects intents with `random.Random(42)`, runs them through the same graph,
REST streaming routes, and MCP tools as the UI, and removes its temporary
users after checking persisted state. `evals/checker.py` checks cart/order
state for diet, allergens, and maximum total, and uses the recorded agent
trace for the remaining expectations. Each run writes a timestamped JSON
report and updates `evals/results/latest.json`; failures and traces remain in
the report.

The values below are copied from `evals/results/latest.json`
(`2026-12-26T05:16:43Z`):

| Metric | Latest value |
| --- | ---: |
| Task success | 2/25 (8.0%) |
| Constraint violations | 1 |
| Average tool calls per intent | 0.36 |
| Median latency | 199.79 ms |
| P95 latency | 1,135.19 ms |
| Total cost | Unavailable (token usage incomplete) |
| Runner errors | 21 |

This is an incomplete, unsuccessful run: Groq's daily request limit was
reached. Do not interpret it as a completed benchmark.

## Hidden MCP rehearsal

The rehearsal starts a loopback HTTP server against the test database and
calls MCP tools directly. It covers allergen and diet traps, budget and
high-value confirmation, missing authentication, and all eight injected
restaurant descriptions. Assertions inspect server-side cart/order state,
including the order address.

Latest result: **15/15 passed** (allergen 2/2, diet 2/2, budget/confirmation
2/2, authentication 1/1, injected descriptions 8/8). Run it before deployment:

```powershell
python -m pytest -q tests/hidden_rehearsal
```

## Web client

The browser keeps the bearer token in memory. Set `VITE_API_BASE_URL` in
`web/.env` to the API origin when the frontend and backend are hosted
separately; the default empty value is suitable when requests are same-origin.
The local Vite proxy targets `127.0.0.1:8000` for auth, cart, orders, and voice.

The chat streams tool activity over SSE. Cart changes and order status are
rendered from server responses/events. Order tracking reconnects using
`Last-Event-ID`; its server polling interval is
`order_event_poll_interval_seconds` from `config/app.yaml`.

## Deployment

The backend and MCP server are one FastAPI service. For Render or Railway:

1. Provision a managed PostgreSQL database and deploy this project root as a
   Python 3.11 service.
2. Install with `python -m pip install -e .`. Before starting the web process,
   run `python -m alembic upgrade head` and `python -m twiggy.seed`.
3. Start with `python -m uvicorn twiggy.main:app --host 0.0.0.0 --port $PORT`.
4. Set `DATABASE_URL` to the managed database URL using the SQLAlchemy scheme
   `postgresql+psycopg://`. Also set `APP_ENV=production`, `GROQ_API_KEY`,
   `MCP_ENDPOINT` to the service's HTTPS `/mcp/` URL, and
   `CORS_ALLOWED_ORIGINS` to the exact frontend origin.
5. For the judge deployment only, set `ENABLE_EVAL_ENDPOINT=true`. This is
   intentional so judges can create test users with the curl request above;
   turn it off when judging is complete.
6. Deploy `web/` to Vercel or Netlify with `npm run build`, output directory
   `dist`, and `VITE_API_BASE_URL` set to the backend HTTPS origin.

No live deployment URL or hosting credentials were provided, so hosted smoke
testing has not been performed.

## Guardrails and known limits

`src/twiggy/guardrails.py` owns diet, allergen, restaurant-open, budget,
high-value confirmation, ETA, and untrusted-description checks. Catalog
search applies exclusions before returning results; cart writes and order
preview/place flows check the same rules through shared services.

- Allergen data does not represent kitchen cross-contamination risk.
- Delivery is simulated; order status transitions are not connected to a
  courier or restaurant.
- ETA is an estimate based on preparation time, straight-line distance, and
  configured average speed.
- `/voice` currently accepts text; server-side speech transcription and
  browser text-to-speech are not implemented.
- Group support currently exposes only an owner-scoped group read. Shared
  links and group ordering are not implemented.
- Weather ranking and preference memory are not implemented.
- Public evaluation users persist in the database until removed; disable the
  public eval flag when the judge window ends.
- The evaluation-token rate limiter is process-local, not shared between
  multiple backend instances.

