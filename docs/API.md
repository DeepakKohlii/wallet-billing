# API reference

| Environment | Base URL |
|---|---|
| Production | `https://wallet.32-237-74-138.sslip.io` |
| Local | `http://localhost:8000` |

- Interactive docs: `/api/docs/` (Swagger UI). OpenAPI schema: `/api/schema/`.
- Postman: import [`postman/wallet-billing.postman_collection.json`](../postman/wallet-billing.postman_collection.json)
  and one of the environments in [`postman/`](../postman/). The requests are ordered as a full
  flow and save tokens, ids and the recharge reference automatically.

All examples below are real responses from the API.

## Conventions

**Auth.** Send `Authorization: Bearer <access>` on every endpoint except register, login,
token refresh and the recharge callback. Access tokens last 60 minutes, refresh tokens 1 day.

**Money** is a string with two decimals (`"500.00"`), in INR.

**Lists** are paginated: `?page=2`, `?page_size=50` (max 100).

```json
{"count": 25, "next": "https://.../?page=2", "previous": null, "results": [ ... ]}
```

**Errors** always have the same shape:

```json
{"detail": "Cannot end a consultation that is unassigned.", "code": "invalid_transition"}
```

Invalid input adds field errors:

```json
{
  "detail": "Invalid input.",
  "code": "invalid",
  "errors": {"password": ["This password is too short. It must contain at least 8 characters."]}
}
```

| Status | `code` | When |
|---|---|---|
| 400 | `invalid` | request body failed validation |
| 400 | `invalid_transition` | action not allowed from the current state |
| 400 | `insufficient_balance` | wallet below 5 x rate when starting |
| 400 | `consultation_in_progress` | user already has a live session |
| 400 | `provider_busy` | provider already in a live session |
| 400 | `provider_not_found` | assign with an unknown or inactive provider |
| 400 | `recharge_not_found` | callback with an unknown reference |
| 400 | `recharge_already_processed` | callback contradicts an earlier result |
| 400 | `idempotency_key_mismatch` | key reused with a different amount |
| 401 | `not_authenticated` / `token_not_valid` | missing or bad token |
| 403 | `permission_denied` | wrong role or wrong side of the session |
| 403 | `authentication_failed` | callback with a wrong webhook secret |
| 404 | `not_found` | not found, or not your session |
| 429 | `throttled` | auth rate limit hit, see `Retry-After` |

**Rate limit.** Register, login and token refresh allow 10 requests per minute per client IP.

---

## Auth

### `POST /api/auth/register/`

No auth. `role` is `USER` (default) or `PROVIDER`; providers must send `per_minute_rate`,
users must not.

```json
{"username": "dr_bob", "email": "bob@example.com", "password": "Str0ngPass!", "role": "PROVIDER", "per_minute_rate": "50"}
```

`201`

```json
{"id": 1, "username": "dr_bob", "email": "bob@example.com", "role": "PROVIDER", "per_minute_rate": "50.00"}
```

### `POST /api/auth/login/`

```json
{"username": "alice", "password": "Str0ngPass!"}
```

`200`

```json
{"refresh": "eyJhbGciOiJIUzI1NiIs...", "access": "eyJhbGciOiJIUzI1NiIs..."}
```

### `POST /api/auth/token/refresh/`

```json
{"refresh": "eyJhbGciOiJIUzI1NiIs..."}
```

`200` `{"access": "eyJhbGciOiJIUzI1NiIs..."}`

### `GET /api/auth/me/`

`200`

```json
{"id": 2, "username": "alice", "email": "", "role": "USER", "per_minute_rate": null}
```

### `PATCH /api/auth/me/`

Providers can change their rate. It applies to sessions started afterwards; running sessions
keep the rate they started with. Users get `400` if they send a rate.

```json
{"per_minute_rate": "60"}
```

### `GET /api/auth/providers/`

`200`

```json
{"count": 1, "next": null, "previous": null, "results": [{"id": 1, "username": "dr_bob", "per_minute_rate": "50.00"}]}
```

---

## Wallet

### `GET /api/wallet/`

`200`

```json
{"balance": "400.00", "updated_at": "2026-12-14T23:10:38+05:30"}
```

### `GET /api/wallet/transactions/`

Newest first. Every balance change is a row with the balance after it.

```json
{
  "count": 3,
  "next": null,
  "previous": null,
  "results": [
    {"id": 3, "txn_type": "DEBIT", "amount": "50.00", "balance_after": "400.00", "description": "Consultation #1 minute 2", "created_at": "2026-12-14T23:10:38+05:30"},
    {"id": 2, "txn_type": "DEBIT", "amount": "50.00", "balance_after": "450.00", "description": "Consultation #1 minute 1", "created_at": "2026-12-14T23:10:38+05:30"},
    {"id": 1, "txn_type": "CREDIT", "amount": "500.00", "balance_after": "500.00", "description": "Recharge RCH-5AA5FBD5F88B40D8", "created_at": "2026-12-14T23:08:28+05:30"}
  ]
}
```

### `POST /api/wallet/recharges/`

Starts a mock recharge (amount 1 to 100000). Nothing is credited until the callback succeeds.
Optional header `Idempotency-Key`: repeating a request with the same key and amount returns the
original recharge with `200` instead of creating a new one.

```json
{"amount": "500"}
```

`201`

```json
{
  "id": 1,
  "reference": "RCH-5AA5FBD5F88B40D8",
  "amount": "500.00",
  "status": "pending",
  "created_at": "2026-12-14T23:08:28+05:30",
  "expires_at": "2026-12-14T23:38:28+05:30",
  "completed_at": null
}
```

A recharge still pending at `expires_at` (30 minutes) becomes `failed`.

### `GET /api/wallet/recharges/`

Your recharges, newest first, same fields as above.

### `POST /api/wallet/recharges/callback/`

The mock payment gateway calls this. No JWT; it needs the header
`X-Webhook-Secret`: `dev-webhook-secret` locally, `wallet-demo-webhook-secret` on the live
demo server (published on purpose so the flow can be tested end to end).
`status` is `success` or `failed`.

```json
{"reference": "RCH-5AA5FBD5F88B40D8", "status": "success"}
```

`200`

```json
{
  "id": 1,
  "reference": "RCH-5AA5FBD5F88B40D8",
  "amount": "500.00",
  "status": "success",
  "created_at": "2026-12-14T23:08:28+05:30",
  "expires_at": "2026-12-14T23:38:28+05:30",
  "completed_at": "2026-12-14T23:08:28+05:30"
}
```

Safe to repeat: the same `success` again returns `200` and credits nothing. A contradicting
status returns `400 recharge_already_processed`; a wrong secret returns
`403 authentication_failed`.

---

## Consultations

Every action returns the full consultation:

```json
{
  "id": 1,
  "user": 2,
  "provider": 1,
  "status": "completed",
  "per_minute_rate": "50.00",
  "started_at": "2026-12-14T23:08:28+05:30",
  "ended_at": "2026-12-14T23:11:08+05:30",
  "ended_by": "user",
  "end_reason": "user_ended",
  "billed_minutes": 2,
  "total_billed": "100.00",
  "duration_seconds": 160,
  "created_at": "2026-12-14T23:08:28+05:30"
}
```

`status`: `unassigned`, `assigned`, `accepted_by_provider`, `in_progress`, `completed`,
`cancelled`. `ended_by`: `user`, `provider`, `system`. `end_reason`: `user_ended`,
`provider_ended`, `insufficient_balance`, `cancelled`. See the
[state diagram](diagrams.md#consultation-state-machine).

| Method | Path | Who | Body | Result |
|---|---|---|---|---|
| POST | `/api/consultations/` | user | none | `201`, status `unassigned` |
| GET | `/api/consultations/` | user or provider | | your sessions, paginated |
| GET | `/api/consultations/{id}/` | participants | | one session |
| POST | `/api/consultations/{id}/assign/` | user | `{"provider_id": 1}` | `assigned` |
| POST | `/api/consultations/{id}/accept/` | assigned provider | none | `accepted_by_provider` |
| POST | `/api/consultations/{id}/start/` | user | none | `in_progress`, rate locked |
| POST | `/api/consultations/{id}/bill/` | participants | none | bills full elapsed minutes |
| POST | `/api/consultations/{id}/end/` | participants | none | bills remaining minutes, `completed` |
| POST | `/api/consultations/{id}/cancel/` | participants | none | `cancelled` (before start only) |

### Start

Requires a balance of at least 5 minutes at the provider's current rate, and neither the user
nor the provider may already be in a live session.

```json
{"detail": "Minimum balance of 250.00 (5 minutes) is required to start. Current balance is 0.00.", "code": "insufficient_balance"}
```

### Bill

Charges every full minute since `started_at` that has not been charged yet. Calling it again in
the same minute charges nothing. If the wallet then cannot cover the next minute, the session
ends with `ended_by: system` and `end_reason: insufficient_balance`; the wallet never goes
negative. In production `bill_active_consultations` also runs every minute, so sessions are
billed even if no client calls this.

### Invalid transitions

```json
{"detail": "Cannot end a consultation that is unassigned.", "code": "invalid_transition"}
```

---

## Full flow with curl

```bash
BASE=https://wallet.32-237-74-138.sslip.io

curl -s -X POST $BASE/api/auth/register/ -H 'Content-Type: application/json' \
  -d '{"username":"dr_bob","password":"Str0ngPass!","role":"PROVIDER","per_minute_rate":"50"}'
curl -s -X POST $BASE/api/auth/register/ -H 'Content-Type: application/json' \
  -d '{"username":"alice","password":"Str0ngPass!"}'

USER=$(curl -s -X POST $BASE/api/auth/login/ -H 'Content-Type: application/json' \
  -d '{"username":"alice","password":"Str0ngPass!"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["access"])')
PROV=$(curl -s -X POST $BASE/api/auth/login/ -H 'Content-Type: application/json' \
  -d '{"username":"dr_bob","password":"Str0ngPass!"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["access"])')

curl -s -X POST $BASE/api/wallet/recharges/ -H "Authorization: Bearer $USER" \
  -H 'Content-Type: application/json' -d '{"amount":"500"}'
curl -s -X POST $BASE/api/wallet/recharges/callback/ -H 'X-Webhook-Secret: wallet-demo-webhook-secret' \
  -H 'Content-Type: application/json' -d '{"reference":"RCH-...","status":"success"}'

curl -s -X POST $BASE/api/consultations/ -H "Authorization: Bearer $USER"
curl -s -X POST $BASE/api/consultations/1/assign/ -H "Authorization: Bearer $USER" \
  -H 'Content-Type: application/json' -d '{"provider_id":1}'
curl -s -X POST $BASE/api/consultations/1/accept/ -H "Authorization: Bearer $PROV"
curl -s -X POST $BASE/api/consultations/1/start/ -H "Authorization: Bearer $USER"
curl -s -X POST $BASE/api/consultations/1/bill/ -H "Authorization: Bearer $USER"
curl -s -X POST $BASE/api/consultations/1/end/ -H "Authorization: Bearer $USER"
```

Use the ids returned by your own requests in place of `1`.
