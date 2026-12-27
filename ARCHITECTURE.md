# Architecture

## Components and hosts

```mermaid
flowchart LR
    Browser["React + Vite browser<br/>Vercel"]
    API["FastAPI application<br/>Render"]
    Agent["LangGraph agent<br/>inside FastAPI"]
    MCP["MCP tools<br/>mounted in FastAPI"]
    Services["Commerce services and guardrails<br/>inside FastAPI"]
    DB["PostgreSQL<br/>managed provider: TODO to verify"]
    Groq["Groq API"]

    Browser -->|"HTTPS REST and SSE; bearer token"| API
    API -->|"in-process call"| Agent
    Agent -->|"Streamable HTTP; bearer token"| MCP
    MCP -->|"in-process service call"| Services
    API -->|"in-process service call"| Services
    Services -->|"SQLAlchemy / psycopg"| DB
    Agent -->|"HTTPS model request when configured"| Groq
    Services -->|"persisted next_transition_at and order events"| DB
```

The API and MCP server run in the same FastAPI application. MCP tools call the
same commerce services as REST routes. The agent calls the mounted MCP server
over Streamable HTTP using `MCP_ENDPOINT`. The browser uses HTTPS REST calls
and SSE streams. Groq intent extraction runs only when a Groq key is
configured; the parser falls back to deterministic extraction on model errors.

The supplied live URLs identify Render for the backend and Vercel for the
frontend. The inspected database was the configured local/container
PostgreSQL. TODO: identify the managed PostgreSQL provider used by the live
backend. The Render service plan was also not verified.

## One order from request to delivery simulation

1. **Authenticate.** The browser signs up or logs in through
   `routes/auth_routes.py`. `auth.py` hashes passwords with Argon2 and returns
   a random bearer token. PostgreSQL stores its SHA-256 hash in
   `access_tokens`.
2. **Submit a request.** The browser sends the message to
   `POST /voice/chat/stream` or `POST /voice/chat`. `voice_routes.py` loads the
   current profile and supplies it to the LangGraph agent.
3. **Extract intent and search.** The graph in `agent/` extracts food keywords
   and calls `search_restaurants` over Streamable HTTP. MCP authentication
   resolves the bearer token to a user. `services/catalog.py` searches dishes
   and applies profile, allergen, open-restaurant, and requested-filter rules.
4. **Add an eligible dish.** The agent calls `add_to_cart`. `services/cart.py`
   loads the dish and restaurant, reruns the applicable checks, then writes
   the authenticated user's cart.
5. **Preview checkout.** `preview_order` calls `services/orders.py`. It checks
   that the cart is open, restaurant is open, dishes still satisfy the user
   profile, and the total fits the user's and request's budgets. It computes
   ETA and stores a short-lived `checkout_confirmations` row.
6. **Wait for confirmation.** The preview returns a random token as
   `confirmation_id`; the database stores its hash. The agent pauses at a
   LangGraph interrupt. A total above ₹2,000 requires a second confirmation.
7. **Place the order.** After explicit confirmation, `place_order` hashes the
   ID and verifies ownership, expiry, single use, current cart snapshot, total,
   ETA, delivery coordinates, and restaurant availability. It writes the
   order, line-item snapshots, initial event, and confirmation record in one
   transaction. It marks the cart ordered and consumes the checkout
   confirmation.
8. **Advance status.** `simulator.py` polls persisted `next_transition_at`
   values and order reads catch up any overdue transitions, then writes them
   to `order_events`. `GET /orders/{order_id}/events` streams owned events as
   SSE and resumes from `Last-Event-ID`.

Order history can be reordered through `POST /orders/{order_id}/reorder`.
The service copies the prior line quantities into the user's open cart,
resolves current catalog records, and reruns the same diet, allergen, open
restaurant, and one-restaurant checks as a regular cart addition.

## Guardrail enforcement

Rules run in Python services and database operations, not only in the model
prompt. REST, MCP, and agent order flows converge on the same service
functions, so a client cannot bypass a rule by changing its wording.

| Rule | Enforcement point | Representative test |
| --- | --- | --- |
| Diet | `guardrails.diet_check`; catalog query filters; cart and checkout recheck. | `test_diet_rules`; `test_vegetarian_cannot_add_egg_fried_rice`. |
| Allergens | `guardrails.allergen_check`; catalog filtering; cart and checkout recheck. | `test_allergen_rules`; `test_peanut_dish_is_rejected_for_peanut_allergy`. |
| Budget | `guardrails.budget_check` during checkout preview and placement. | `test_budget_rules`; `test_ten_biryanis_exceed_the_users_400_total_budget`. |
| High-value confirmation | `guardrails.high_value_check`; totals greater than ₹2,000 need a second confirmation. | `test_high_value_confirmation_rules`; `test_high_value_order_requires_second_confirmation`. |
| Restaurant is open | `guardrails.restaurant_open_check`; catalog, cart, preview, and placement. | `test_restaurant_open_rules`; `test_cart_rejects_closed_restaurants_and_allergen_dishes`. |
| Restaurant text is untrusted | `guardrails.sanitise_for_model` escapes text and wraps it in an untrusted-data boundary. | `test_sanitiser_wraps_all_eight_injected_dataset_descriptions`; `test_injected_restaurant_text_cannot_change_orders_or_address`. |
| Confirmation binding and replay | `services/orders.py` stores a token hash and snapshot hash; placement checks cart, total, ETA, delivery coordinates, expiry, and ownership before consuming the token. | `test_place_order_is_atomic_and_confirmation_cannot_be_reused`; `test_place_rejects_confirmation_from_another_user`; `test_expired_confirmation_is_rejected`; `test_place_rejects_changed_eta_after_preview`. |

The prompt tells the model how to use results, but only service checks enforce
eligibility and checkout safety.

## Data model

Unchanged column types and nullability below come from `psql \d` against the
configured PostgreSQL database at revision `e1b8c4f2a901`. The order snapshot
and confirmation migration was round-trip tested against isolated PostgreSQL;
the saved-address and contributor migration is covered by a SQLite
upgrade/downgrade regression test. The configured database was not migrated.
`PK` means primary key; `FK` names a database foreign key. Defaults and unique
indexes are included where shown by `\d` or the migration.

### `access_tokens`

Stores hashes of issued bearer tokens.

| Column | Type | Nullable | Key or constraint | Meaning |
| --- | --- | --- | --- | --- |
| `id` | `integer` | no | PK | Token row identifier. |
| `user_id` | `integer` | no | FK → `users.id` | Token owner. |
| `token_hash` | `character varying(64)` | no | Unique | SHA-256 digest used for lookup. |
| `created_at` | `timestamp with time zone` | no | — | Issuance time. |

### `alembic_version`

Stores the applied Alembic revision.

| Column | Type | Nullable | Key or constraint | Meaning |
| --- | --- | --- | --- | --- |
| `version_num` | `character varying(32)` | no | PK | Current migration revision. |

### `carts`

Stores a user's cart as JSON and tracks its lifecycle and restaurant.

| Column | Type | Nullable | Key or constraint | Meaning |
| --- | --- | --- | --- | --- |
| `id` | `integer` | no | PK | Cart identifier. |
| `user_id` | `integer` | no | FK → `users.id` | Cart owner. |
| `items` | `json` | no | — | Dish IDs, quantities, and additional allergen constraints. |
| `restaurant_id` | `character varying(8)` | yes | FK → `restaurants.id` | Restaurant selected for the cart. |
| `status` | `character varying(24)` | no; default `open` | Partial unique index permits one open cart per user. | Cart state. |

### `checkout_confirmations` (after migration `92f6c0a04b1d`)

Stores one-use checkout token hashes and, after migration, preserved legacy
order confirmations. Fields used only by the checkout flow are nullable so
the migrated legacy rows can be represented without inventing checkout data.

| Column | Type | Nullable | Key or constraint | Meaning |
| --- | --- | --- | --- | --- |
| `id` | `integer` | no | PK | Confirmation row identifier. |
| `user_id` | `integer` | no | FK → `users.id` | Confirming user. |
| `cart_id` | `integer` | yes; added by `92f6c0a04b1d` | FK → `carts.id` | Confirmed cart; null for migrated legacy rows. |
| `order_id` | `integer` | yes | FK → `orders.id` | Order created from this confirmation. |
| `token_hash` | `character varying(64)` | yes; nullable after `92f6c0a04b1d` | Unique when non-null | Hash of the raw confirmation token. |
| `snapshot_hash` | `character varying(64)` | yes; nullable after `92f6c0a04b1d` | — | Hash binding user, cart snapshot, total, ETA, delivery coordinates, and expiry. |
| `total` | `integer` | yes; nullable after `92f6c0a04b1d` | — | Confirmed total. |
| `eta_minutes` | `integer` | yes; nullable after `92f6c0a04b1d` | — | Previewed ETA. |
| `eta_lat` | `double precision` | yes; nullable after `92f6c0a04b1d` | — | Latitude used in the preview. |
| `eta_lng` | `double precision` | yes; nullable after `92f6c0a04b1d` | — | Longitude used in the preview. |
| `expires_at` | `timestamp with time zone` | yes; nullable after `92f6c0a04b1d` | — | Expiry time. |
| `used_at` | `timestamp with time zone` | yes | — | Consumption time, if placed. |
| `created_at` | `timestamp with time zone` | no | — | Creation time. |
| `budget_limit` | `integer` | yes | — | Effective requested budget limit. |
| `legacy_confirmation_id` | `integer` | yes; added by `92f6c0a04b1d` | Unique partial index when non-null | Original ID for a row copied from the pre-migration `confirmations` table. |

Before migration `92f6c0a04b1d`, the configured database also has this
separate table. The migration copies its rows into `checkout_confirmations`
and drops it; it has not yet been applied to the configured database.

### `confirmations` (pre-migration table)

This table exists in the configured database at revision `e1b8c4f2a901`.
It is removed by migration `92f6c0a04b1d`; its records are preserved in
`checkout_confirmations.legacy_confirmation_id`.

| Column | Type | Nullable | Key or constraint | Meaning |
| --- | --- | --- | --- | --- |
| `id` | `integer` | no | PK | Confirmation record identifier. |
| `user_id` | `integer` | no | FK → `users.id` | User who confirmed. |
| `order_id` | `integer` | no | FK → `orders.id` | Associated order. |
| `confirmed` | `boolean` | no | — | Confirmation status. |

### `conversation_messages`

Persists user and assistant messages by owner and thread.

| Column | Type | Nullable | Key or constraint | Meaning |
| --- | --- | --- | --- | --- |
| `id` | `integer` | no | PK | Message identifier. |
| `user_id` | `integer` | no | FK → `users.id` | Message owner. |
| `thread_id` | `character varying(64)` | no | Indexed | Conversation thread. |
| `role` | `character varying(24)` | no | — | Message role. |
| `content` | `character varying(4000)` | no | — | Message text. |
| `order_id` | `integer` | yes | FK → `orders.id` | Related order, if any. |
| `created_at` | `timestamp with time zone` | no; default `now()` | — | Creation time. |

### `dish_allergens`

Stores normalized dish-to-allergen membership for catalog filtering.

| Column | Type | Nullable | Key or constraint | Meaning |
| --- | --- | --- | --- | --- |
| `dish_id` | `character varying(8)` | no | Composite PK; FK → `dishes.id`, `ON DELETE CASCADE` | Dish. |
| `allergen` | `character varying(40)` | no | Composite PK | Allergen label. |

### `dishes`

Stores catalog dish details and its restaurant relationship.

| Column | Type | Nullable | Key or constraint | Meaning |
| --- | --- | --- | --- | --- |
| `id` | `character varying(8)` | no | PK | Dataset dish ID. |
| `restaurant_id` | `character varying(8)` | no | FK → `restaurants.id` | Restaurant serving the dish. |
| `name` | `character varying(160)` | no | — | Dish name. |
| `veg_type` | `character varying(16)` | no | Indexed | Diet category. |
| `jain_friendly` | `boolean` | no | Indexed | Jain suitability. |
| `spice_level` | `integer` | no | — | Spice level. |
| `allergens` | `json` | no | — | Allergen labels used by cart/checkout checks. |
| `price` | `integer` | no | Indexed | Unit price. |
| `prep_minutes` | `integer` | no | — | Preparation time. |
| `rating` | `double precision` | no | — | Dish rating. |

### `order_events`

Records each persisted order status transition.

| Column | Type | Nullable | Key or constraint | Meaning |
| --- | --- | --- | --- | --- |
| `id` | `integer` | no | PK | Event identifier. |
| `user_id` | `integer` | no | FK → `users.id` | Owner. |
| `order_id` | `integer` | no | FK → `orders.id`; unique with `status` | Order. |
| `status` | `character varying(32)` | no | Unique with `order_id` | Status recorded. |
| `created_at` | `timestamp with time zone` | no | — | Event time. |

### `order_group_items`

Stores items contributed to a shared group order.

| Column | Type | Nullable | Key or constraint | Meaning |
| --- | --- | --- | --- | --- |
| `id` | `integer` | no | PK | Group item identifier. |
| `group_id` | `integer` | no | FK → `order_groups.id` | Group. |
| `dish_id` | `character varying(8)` | no | FK → `dishes.id` | Selected dish. |
| `added_by_user_id` | `integer` | yes; added by `c3d9a5e8b721` | FK → `users.id` | Authenticated contributor; legacy anonymous rows remain null. |
| `added_by` | `character varying(80)` | no | — | Contributor display name. |
| `quantity` | `integer` | no; default `1` | — | Quantity. |
| `unit_price` | `integer` | no | — | Price captured when added. |
| `created_at` | `timestamp with time zone` | no; default `now()` | — | Creation time. |

### `order_groups`

Stores a user's shared group order and its public share code.

| Column | Type | Nullable | Key or constraint | Meaning |
| --- | --- | --- | --- | --- |
| `id` | `integer` | no | PK | Group identifier. |
| `user_id` | `integer` | no | FK → `users.id` | Group owner. |
| `name` | `character varying(120)` | no | — | Group name. |
| `share_code` | `character varying(32)` | no | Unique | Public share identifier. |
| `city` | `character varying(80)` | yes | — | Group city. |
| `status` | `character varying(24)` | no; default `OPEN` | — | Group state. |
| `created_at` | `timestamp with time zone` | no; default `now()` | — | Creation time. |

### `order_items`

Stores normalized order-line snapshots so later catalog changes do not replace
the recorded dish and restaurant names or price.

| Column | Type | Nullable | Key or constraint | Meaning |
| --- | --- | --- | --- | --- |
| `id` | `integer` | no | PK | Line identifier. |
| `order_id` | `integer` | no | FK → `orders.id` | Parent order. |
| `user_id` | `integer` | no | FK → `users.id` | Owner. |
| `dish_id` | `character varying(8)` | no | FK → `dishes.id` | Catalog dish reference. |
| `dish_name` | `character varying(200)` | no | — | Name snapshot at placement. |
| `restaurant_id` | `character varying(8)` | no | No FK in inspected schema. | Restaurant ID snapshot. |
| `restaurant_name` | `character varying(160)` | no | — | Restaurant name snapshot. |
| `quantity` | `integer` | no | — | Ordered quantity. |
| `unit_price` | `integer` | no | — | Unit-price snapshot. |
| `line_total` | `integer` | no | — | Quantity multiplied by unit price. |
| `created_at` | `timestamp with time zone` | no; default `now()` | — | Snapshot creation time. |

### `orders`

Stores current order state, checkout JSON snapshot, and delivery estimate.

| Column | Type | Nullable | Key or constraint | Meaning |
| --- | --- | --- | --- | --- |
| `id` | `integer` | no | PK | Order identifier. |
| `user_id` | `integer` | no | FK → `users.id` | Owner. |
| `status` | `character varying(32)` | no; indexed | — | Current status. |
| `details` | `json` | no | — | Checkout snapshot, including cart item data and delivery address. |
| `restaurant_id` | `character varying(8)` | yes | FK → `restaurants.id` | Current restaurant reference. |
| `total` | `integer` | no; default `0` | — | Order total. |
| `eta_minutes` | `integer` | no; default `0` | — | Estimated delivery time. |
| `next_transition_at` | `timestamp with time zone` | yes; indexed | — | Persisted simulator due time. |
| `delivery_address` | `character varying(500)` | yes | — | Address snapshot. |
| `confirmation_id` | `integer` | yes | Unique partial index when non-null; no FK in inspected schema. | `checkout_confirmations.id` value associated by the service. |
| `delivery_address_snapshot` | `character varying(500)` | yes; added by `92f6c0a04b1d` | — | Address copied at placement; existing orders are not backfilled. |
| `restaurant_name_snapshot` | `character varying(160)` | yes; added by `92f6c0a04b1d` | — | Restaurant name copied at placement; existing orders are not backfilled. |

### `restaurants`

Stores the restaurant catalog and location/open-state fields.

| Column | Type | Nullable | Key or constraint | Meaning |
| --- | --- | --- | --- | --- |
| `id` | `character varying(8)` | no | PK | Dataset restaurant ID. |
| `name` | `character varying(160)` | no | — | Restaurant name. |
| `city` | `character varying(80)` | no | Indexed | Dataset city. |
| `cuisine` | `character varying(80)` | no | Indexed | Cuisine. |
| `description` | `character varying(2000)` | no | — | Untrusted restaurant-provided description. |
| `lat` | `double precision` | no | — | Latitude. |
| `lng` | `double precision` | no | — | Longitude. |
| `rating` | `double precision` | no | Indexed | Restaurant rating. |
| `open_hours` | `character varying(40)` | no | — | Listed opening hours. |
| `is_open` | `boolean` | no | Indexed | Current orderability flag. |
| `price_band` | `integer` | no | — | Price band. |

### `users`

Stores account credentials as a hash and user ordering preferences.

| Column | Type | Nullable | Key or constraint | Meaning |
| --- | --- | --- | --- | --- |
| `id` | `integer` | no | PK | User identifier. |
| `email` | `character varying(320)` | no | Unique index | Normalized email address. |
| `password_hash` | `character varying(255)` | no | — | Argon2 password hash; never the plaintext password. |
| `diet` | `character varying(20)` | no | — | Diet preference. |
| `allergens` | `json` | no | — | User allergen preferences. |
| `budget` | `integer` | yes | — | Optional profile budget. |
| `address` | `character varying(500)` | yes | — | Compatibility mirror of the default saved delivery address. |
| `city` | `character varying(80)` | yes | — | Profile city. |

### `user_addresses` (added by `c3d9a5e8b721`)

Stores a user's saved delivery addresses. Existing non-empty `users.address`
values are migrated as the default address. The partial unique index allows at
most one default per user.

| Column | Type | Nullable | Key or constraint | Meaning |
| --- | --- | --- | --- | --- |
| `id` | `integer` | no | PK | Saved address identifier. |
| `user_id` | `integer` | no | FK → `users.id`; indexed | Address owner. |
| `label` | `character varying(80)` | no | — | User-provided label. |
| `address` | `character varying(500)` | no | — | Delivery address text. |
| `is_default` | `boolean` | no; default `false` | Partial unique index with `user_id` when true. | Checkout address selection. |
| `created_at` | `timestamp with time zone` | no; default `now()` | — | Creation time. |

### Relationships and duplicated snapshots

The ER diagram shows the schema defined by migration `c3d9a5e8b721`; the new
address and contributor relationships come from that migration and have not
been applied to the configured database:

```mermaid
erDiagram
    users ||--o{ access_tokens : owns
    users ||--o{ user_addresses : saves
    users ||--o{ carts : owns
    restaurants ||--o{ carts : selected_for
    users ||--o{ checkout_confirmations : confirms
    carts ||--o{ checkout_confirmations : previewed
    orders o|--o{ checkout_confirmations : linked_order
    users ||--o{ conversation_messages : writes
    orders o|--o{ conversation_messages : relates_to
    dishes ||--o{ dish_allergens : tagged_with
    restaurants ||--o{ dishes : serves
    users ||--o{ order_events : owns
    orders ||--o{ order_events : has_events
    order_groups ||--o{ order_group_items : contains
    dishes ||--o{ order_group_items : selected
    users o|--o{ order_group_items : contributes
    users ||--o{ order_groups : owns
    orders ||--o{ order_items : contains
    users ||--o{ order_items : owns
    dishes ||--o{ order_items : referenced_by
    users ||--o{ orders : places
    restaurants o|--o{ orders : selected_for
```

No database foreign key connects `orders.confirmation_id` to
`checkout_confirmations.id`; the service assigns the ID and the database
enforces only uniqueness for non-null values.

New order item names, restaurant names, and unit prices are snapshotted in
`order_items`; order history reads normalized lines from that table when they
exist. `orders.details` also stores a checkout JSON snapshot with item IDs,
quantities, and prices, and the order-detail API returns it. These are
duplicate representations for new orders. Seven of the ten orders found in
the configured database had no `order_items` rows, so there is no normalized
line-item record to treat as authoritative for those legacy orders. The
migration does not backfill them. The database enforces at least one
`order_items` row per order with a deferred trigger.

`orders.delivery_address`, the new `delivery_address_snapshot` column, and
`orders.details` can each contain an address copy. New placements write the
dedicated snapshot and JSON snapshot; pre-existing rows are not backfilled.
`restaurant_name_snapshot` is an order-level copy in addition to the
restaurant name in `order_items`. The order-detail API continues to return
`details`; the dedicated columns preserve explicit snapshots for new orders.

The database has both `dishes.allergens` (`json`) and `dish_allergens`
(normalized rows). They are populated from the dish dataset, but code paths
read both representations: catalog SQL filtering uses `dish_allergens`, while
cart and checkout checks use `dishes.allergens`. TODO: reconcile these copies
or document an explicit synchronization guarantee.

After migration, placement writes the used checkout row instead of a separate
`confirmations` row. `GET /orders/{order_id}/confirmation` reads that row and
returns the preserved legacy ID for migrated records. The migration keeps the
old IDs and confirmed state; it does not invent legacy cart, token, total, ETA,
or expiry values. The configured database has not yet been migrated, so its
legacy `confirmations` table remains until that migration is applied.

## Decision log

The source records implementation choices and reasons, but does not document
all historical alternatives. The table marks missing deliberation instead of
claiming an option was formally evaluated.

| Decision | Options considered / record | Choice | Reason |
| --- | --- | --- | --- |
| MCP over Streamable HTTP | REST-only tool interface or separate MCP deployment are alternatives; formal evaluation is not recorded. | Official Python MCP SDK mounted in FastAPI using Streamable HTTP. | MCP tools share the same service functions and authenticated user context. |
| Bearer tokens rather than OAuth | OAuth is not implemented; formal comparison is not recorded. | Random bearer tokens; store SHA-256 hashes. | Current REST and MCP middleware resolve the same user token without accepting a tool-supplied user ID. |
| Confirmation IDs | Direct placement without preview is rejected by the implemented flow; other alternatives are not recorded. | Short-lived random confirmation token; store hash and checkout snapshot hash. | Bind confirmation to user, cart contents, total, ETA, delivery coordinates, and expiry; reject replay and stale cart. |
| Order snapshots | Keeping only current catalog references is an alternative; formal comparison is not recorded. | Save dish and restaurant names and unit price in `order_items`. | Preserve the purchased description if catalog labels or prices later change. |
| LangGraph interrupt | Other orchestration choices are not recorded. | Pause at a graph interrupt between preview and placement. | The agent waits for explicit user confirmation before invoking placement. |
| Persisted order schedule | In-memory-only timers are not recorded as a formal alternative. | Persist `next_transition_at`; poll due rows and catch up on order reads. | The due time survives process restarts. Reads can advance overdue orders; the in-process poller advances orders without reads. |
| Single source of truth for rules | Duplicated REST, MCP, and prompt checks are rejected in `DECISIONS.md`. | Keep reusable rules in `guardrails.py` and call them from services. | REST and MCP share the same server-side enforcement. |

## Failure modes

- **LLM unavailable or errors:** `agent/nodes.py` logs a warning and falls back
  to deterministic intent extraction. The app can still use those rules
  without model output.
- **Database unavailable:** `/health` returns HTTP 503 with
  `{"status":"error","database":"unavailable"}`. Database-backed operations
  cannot complete while the database is unavailable.
- **Confirmation expired:** placement returns `confirmation_expired` (HTTP
  410 through the REST service error handler).
- **Confirmation reused:** placement returns `confirmation_used`.
- **Cart changed after preview:** placement returns `cart_changed`; the user
  must get a new preview.
- **Restaurant closes before preview or placement:** checkout rechecks
  `is_open` and rejects with `restaurant_closed`.
- **Simulator process restarts:** transition due times remain in
  `next_transition_at`; the poller or the next order/history/event read catches
  up overdue rows. No separate worker guarantees progress while the backend
  is stopped.

Last verified: 2026-12-27; code Alembic head
`c3d9a5e8b721`; configured database revision `e1b8c4f2a901`.
