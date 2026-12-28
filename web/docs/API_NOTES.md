# Twiggy API Notes (Step 0)

Live spec checked: `https://twiggy-genie-7wtb.onrender.com/openapi.json`.

## Route inventory

Bearer auth means `Authorization: Bearer <access_token>` unless marked otherwise.

| Feature / route | Method and path | Auth | Request fields | Response fields | Status |
|---|---|---|---|---|---|
| Health | GET /health | No | — | `status`, `database` | Available |
| Eval token | POST /api/eval/token | Eval key/public flag (route-specific) | `diet`, `allergens`, `budget`, `city`; optionally header `x-eval-key` | public: `token`; gated: `user_id`, `access_token` | Available |
| Signup | POST /auth/signup | No | `email`, `password` | `id`, `email`, `diet`, `allergens`, `budget`, `address`, `city` | Available |
| Login | POST /auth/login | No | `email`, `password` | `access_token`, `token_type`, `user` (`id`, `email`, `diet`, `allergens`, `budget`, `address`, `city`) | Available |
| Logout | POST /auth/logout | Bearer | — | 204/no body | Available |
| Profile | GET /auth/profile | Bearer | — | `id`, `email`, `diet`, `allergens`, `budget`, `address`, `city` | Available |
| Profile by ID | GET /auth/profile/{user_id} | Bearer | path `user_id` | same profile fields | Available |
| Update profile | PATCH /auth/profile | Bearer | optional `diet`, `allergens`, `budget`, `address`, `city` | same profile fields | Available |
| List addresses | GET /auth/addresses | Bearer | — | array: `id`, `label`, `address`, `is_default` | Available |
| Add address | POST /auth/addresses | Bearer | `label`, `address`, `is_default` | `id`, `label`, `address`, `is_default` | Available |
| Default address | POST /auth/addresses/{address_id}/default | Bearer | path `address_id` | `id`, `label`, `address`, `is_default` | Available |
| Remove address | DELETE /auth/addresses/{address_id} | Bearer | path `address_id` | 204/no body | Available |
| Cart | GET /cart | Bearer | — | `id`, `restaurant_id`, `items`, `total`; empty cart may use `null` IDs | Available |
| Add cart item | POST /cart/items | Bearer | `dish_id`, `quantity`, `replace_dish_id`, `additional_allergens` | cart-shaped dict (`id`, `restaurant_id`, `items`, `total`) | Available |
| Update cart item | PATCH /cart/items/{dish_id} | Bearer | path `dish_id`; body `quantity` | cart-shaped dict | Available |
| Remove cart item | DELETE /cart/items/{dish_id} | Bearer | path `dish_id` | cart-shaped dict | Available |
| Cart by ID | GET /cart/{cart_id} | Bearer | path `cart_id` | `id`, `restaurant_id`, `items` | Available |
| Catalog search | GET /catalog/search | Bearer | query: `query`, `city`, `cuisine`, `restaurant_id`, `veg`, `min_price`, `max_price`, `min_rating`, `max_eta_minutes`, `min_spice_level`, `max_spice_level`, `additional_allergens`, `user_lat`, `user_lng` | array of `dish`, `restaurant`, `eta_minutes` | Available |
| Restaurant menu | GET /catalog/restaurants/{restaurant_id}/menu | Bearer | path `restaurant_id` | `restaurant`, `dishes` (`dish`, `can_order`, `reasons`) | Available |
| Suggestions | GET /catalog/suggestions | Bearer | query `city`, `weather`, `hour` | service-defined suggestion object | Available |
| Create group | POST /groups | Bearer | `name`, `city` | service-defined group object | Available |
| Shared group | GET /groups/shared/{share_code} | No | path `share_code` | service-defined group object | Available |
| Add shared item | POST /groups/shared/{share_code}/items | Bearer | path `share_code`; `dish_id`, `added_by`, `quantity` | service-defined group object | Available |
| Get group | GET /groups/{group_id} | Bearer | path `group_id` | service-defined group object | Available |
| Sync group cart | POST /groups/{group_id}/sync-cart | Bearer | path `group_id` | cart/group service response | Available |
| Orders | GET /orders | Bearer | — | array `id`, `status`, `total`, `eta_minutes` | Available |
| Order history | GET /orders/history | Bearer | — | array of history records (service-defined) | Available |
| Preview | POST /orders/preview | Bearer | `user_lat`, `user_lng`, `budget_limit` | `confirmation_id`, `items`, `subtotal`, `delivery_fee`, `total`, `eta_minutes`, `expires_at`, `requires_second_confirmation`, `preview_text` | Available |
| Place | POST /orders/place | Bearer | `confirmation_id`, `confirm_high_value` | `id`, `status`, `total`, `eta_minutes`, `details` | Available |
| Cancel | POST /orders/{order_id}/cancel | Bearer | path `order_id` | cancelled order-shaped response (`id`, `status`, `total`, `eta_minutes`, `details`) | Available |
| Reorder | POST /orders/{order_id}/reorder | Bearer | path `order_id` | `id`, `status`, `total`, `eta_minutes`, `details` | Available |
| Confirmation | GET /orders/{order_id}/confirmation | Bearer | path `order_id` | `id`, `order_id`, `confirmed` | Available |
| Order events | GET /orders/{order_id}/events | Bearer/SSE | path `order_id`; optional header `Last-Event-ID` | SSE `order_status`: `order_id`, `status`, `created_at`; terminal stream ends | Available |
| Order detail | GET /orders/{order_id} | Bearer | path `order_id` | `id`, `status`, `total`, `eta_minutes`, `details`, `events` (`status`, `created_at`) | Available |
| Chat | POST /voice/chat | Bearer | `message`, `thread_id`, optional `confirmation_id` | `thread_id`, `message`, `pending_confirmation`, `interrupt`, `placed_order`, `last_options` | Available |
| Chat stream | POST /voice/chat/stream | Bearer/SSE | `message`, `thread_id`, optional `confirmation_id` | SSE events listed below | Available |
| Confirm stream | POST /voice/confirm/{thread_id}/stream | Bearer/SSE | path `thread_id`; body `confirmation_id` | SSE events listed below | Available |
| Chat history | GET /voice/history | Bearer | optional query `thread_id` | array of conversation-history records | Available |
| Delete history | DELETE /voice/history | Bearer | optional query `thread_id` | `deleted` | Available |
| Thread state | GET /voice/state/{thread_id} | Bearer | path `thread_id` | `pending_confirmation` | Available |
| Refresh preview | POST /voice/refresh/{thread_id} | Bearer | path `thread_id` | `pending_confirmation` | Available |

## Live OpenAPI comparison

The live spec was reachable. Its paths and HTTP methods match the repository routes listed above, including `/groups` (not `/group`) and all `/voice/history` methods. No route/method mismatch was found. Live and local generated schemas should still be treated as authoritative for exact generated-envelope details, because several route responses are untyped `dict[str, Any]` or service-defined.

## Exact schema-derived fields

- `SignupRequest` / `LoginRequest`: `email` (valid normalized email), `password` (`SecretStr`, 8–128 characters).
- `LoginResponse`: `access_token`, `token_type`, `user`.
- `UserProfile`: `id`, `email`, `diet`, `allergens`, `budget`, `address`, `city`.
- `ProfileUpdate`: optional `diet`, `allergens`, `budget`, `address`, `city`; extras forbidden. `budget` must be positive. `diet` and `allergens` cannot be sent as null.
- `AddressCreateRequest`: `label`, `address`, `is_default`; extras forbidden.
- `AddressResponse`: `id`, `label`, `address`, `is_default`.
- `CartAddRequest`: `dish_id`, `quantity` (1–100), `replace_dish_id`, `additional_allergens`; extras forbidden.
- `CartQuantityRequest`: `quantity` (1–100).
- `PreviewOrderRequest`: `user_lat`, `user_lng`, optional `budget_limit`.
- `PlaceOrderRequest`: `confirmation_id` (43 characters), `confirm_high_value`.

## Catalog shapes and parameters

Catalog search is `GET /catalog/search` and is bearer-authenticated. Parameters are:

`query`, `city`, `cuisine`, `restaurant_id`, `veg`, `min_price`, `max_price`, `min_rating`, `max_eta_minutes`, `min_spice_level`, `max_spice_level`, `additional_allergens`, `user_lat`, `user_lng`.

Search returns an array of `{dish, restaurant, eta_minutes}`.

Dish fields: `id`, `restaurant_id`, `name`, `veg_type`, `jain_friendly`, `spice_level`, `allergens`, `price`, `prep_minutes`, `rating`.

Restaurant fields: `id`, `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating`, `is_open`, `price_band`.

Menu `GET /catalog/restaurants/{restaurant_id}/menu` returns `{restaurant, dishes}`; each dish entry is `{dish, can_order, reasons}` and reasons are `{code, message}`.

## Cart, preview, place, and order shapes

- Cart: `{id, restaurant_id, items, total}`. Cart items have `dish_id`, `name`, `quantity`, `unit_price`, `line_total`, `allergens`, `additional_allergens`. An empty cart may have `id: null`, `restaurant_id: null`, `items: []`, `total: 0`.
- Preview: `{confirmation_id, items, subtotal, delivery_fee, total, eta_minutes, expires_at, requires_second_confirmation, preview_text}`.
- Place: `{id, status, total, eta_minutes, details}`.
- Order list: `{id, status, total, eta_minutes}`.
- Order detail: `{id, status, total, eta_minutes, details, events: [{status, created_at}]}`.

The UI must not calculate or invent cart totals or ETA. It may only display values returned by the server.

## Voice/stream response

`POST /voice/chat/stream` and `POST /voice/confirm/{thread_id}/stream` are Server-Sent Events (`text/event-stream`).

The stream emitter can send:

- `tool_call`: `type`, `call_id`, `name`, `arguments`, `status` (`running`, `success`, or `error`), plus `code` on errors.
- `cart`: `type`, `cart`.
- `order`: `type`, `order`.
- `token`: `type`, `text`.
- terminal `done`: `_response_payload` — `thread_id`, `message`, `pending_confirmation`, `interrupt`, `placed_order`, `last_options`.
- `error`: `code`, `message`.

The SSE envelope is `event: <name>\ndata: <JSON>\n\n`. Dynamic event names are the payload `type` for emitter events; terminal names are `done`, `error`, and close (no final SSE frame).

Non-stream `POST /voice/chat` returns `thread_id`, `message`, `pending_confirmation`, `interrupt`, `placed_order`, `last_options`.

Order events `GET /orders/{order_id}/events` is also SSE (`text/event-stream`) and emits `order_status` with `order_id`, `status`, `created_at`, plus SSE `id`/`Last-Event-ID`; terminal status ends the stream.

## Error envelopes

- Backend `ServiceError` responses: `{"code": "...", "detail": "..."}`.
- FastAPI `HTTPException`/validation responses commonly use `{"detail": "..."}` or validation `{"detail": [...]}`.
- 204 responses have no body.
- Display the human-readable `detail` or `message` when present; for `ServiceError`, `code` may be used internally and `detail` shown. Network failure in the frontend should be "Can't reach Twiggy right now. Check your connection."

## Cities and dataset lists

There is no city-list endpoint and `config/app.yaml` contains no city list. The dataset restaurant cities are **Bengaluru, Mumbai, Delhi, Hyderabad, Pune, Chennai** (from `data/restaurants.json`/CSV). These are dataset cities, not a city list returned by `config/app.yaml`.

Dataset allergens are **dairy, egg, gluten, peanut, shellfish, soy, tree_nut**.

## Feature availability

| Feature | Status | Notes |
|---|---|---|
| Sign-in/account/profile | Available | Signup/login/profile/address routes exist. |
| Saved addresses | Available | Full CRUD/default-address routes exist. |
| Catalog/search/menu | Available | Search, menu, and suggestions routes exist. |
| Cart | Available | Server cart and mutation routes exist. |
| Preview/place order | Available | Preview/place routes exist. |
| Order history/detail/status | Available | List/history/detail and SSE order events exist; list records do not include created_at. |
| Group ordering | Available | `/groups` routes exist, but the frontend should use exact live service payloads and verify UX support. |
| City list | Needs backend | No city-list endpoint; fallback dataset cities are not returned by an API endpoint. |
| Preferences/allergens source | Partial backend | Profile update and addresses exist; allergen choices can come from dataset, but no dedicated preferences/allergen-list endpoint was found. |
| Dedicated order cancellation policy field | Partial backend | Cancellation is server-enforced in route/service logic; list/detail response does not clearly expose a cancellation-allowed boolean. |
