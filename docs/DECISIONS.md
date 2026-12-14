# Implementation decisions

## Structure

- Three apps under `apps/`: `accounts` (users, roles, JWT), `wallet` (wallet, ledger,
  recharges) and `consultations` (sessions, state machine, billing). `apps/common` holds
  shared permissions, pagination and error handling.
- Views stay thin: validate input, call a service, serialize the result. All money and state
  changes live in `services.py`, so the rules are in one place and are tested directly.

## Money and the wallet

- Amounts are `Decimal` with 2 decimal places, never floats.
- `wallet.services.credit()` and `debit()` are the only code that changes a balance. Each runs
  in a transaction, locks the wallet row with `select_for_update()` and writes a
  `WalletTransaction` with `balance_after`, so every rupee can be traced.
- The balance is protected twice: the service refuses a debit larger than the balance, and a
  database `CHECK (balance >= 0)` rejects anything that slips past.

## Recharge idempotency

- A recharge starts `pending` with a unique reference. The mock gateway completes it through
  `POST /api/wallet/recharges/callback/`, authenticated by a shared secret header (compared in
  constant time).
- The callback locks the recharge row and only acts while it is `pending`. A repeated
  `success` returns 200 with the current state and credits nothing; a conflicting update
  (`success` after `failed`) returns 400. The credit and the status change commit together.
- Clients may send an `Idempotency-Key` header when initiating, so a retried request returns
  the original recharge instead of creating a duplicate. Keys are unique per user in the
  database, which also covers two identical requests racing.
- Recharges still pending after 30 minutes (`RECHARGE_EXPIRY_MINUTES`) are marked `failed`,
  both lazily when a late callback arrives and by the `expire_pending_recharges` command.

## State machine

- One table, `TRANSITIONS`, lists every action with its allowed source states and target. Each
  action locks the consultation row before checking, so two concurrent requests cannot both
  move it.
- Invalid transitions return `400` with `code: invalid_transition`. Acting on someone else's
  session is a permission problem rather than a state problem, so it returns `403` (wrong role
  or not your side of the session) or `404` (not part of the session at all).
- The spec does not say who assigns a provider; here the user picks one from
  `GET /api/auth/providers/` and assigns it.
- "One live session per user" is enforced by a service check and a partial unique index on
  `status = in_progress`. The same rule is applied to providers, since a 1:1 consultation
  provider cannot be in two calls at once. Providers can still accept new bookings while busy.
- The provider's current rate is copied onto the session at start, so later rate changes do
  not affect a running session.

## Per-minute billing

- Only full elapsed minutes are billable: `(now - started_at) // 60`. A partial minute at the
  end is not charged.
- Billing walks from `billed_minutes + 1` up to the elapsed minute and charges each one. Each
  charge inserts a `BillingCharge` row that is unique per `(consultation, minute_number)`,
  and the consultation row is locked during billing. Calling billing repeatedly, or late, is
  therefore safe: it never charges a minute twice and it catches up on missed minutes.
- After charging, if the wallet cannot cover the next minute the session is completed with
  `ended_by=system` and `end_reason=insufficient_balance`. This matches the spec example: with
  ₹290 at ₹50/min, five minutes are charged, ₹40 remains and the session ends.
- If billing runs late and the wallet runs out part way, it stops at the last minute it could
  pay for, so the balance can never go negative.
- Ending a session (by user or provider) bills the remaining full minutes first.
- Billing is synchronous as allowed by the spec. It can be triggered by `POST /bill/` (for
  example a client heartbeat) and by the `bill_active_consultations` command, which runs every
  minute from cron in the deployed environment. Because of that interval, a session can run
  up to about a minute past its last paid minute before the system ends it.

## API conventions

- JWT auth via `djangorestframework-simplejwt` (60 minute access, 1 day refresh).
- Every error has the same shape: `{"detail": "...", "code": "..."}`, plus `errors` for field
  validation, so clients can branch on `code`.
- List endpoints are paginated (20 per page, `page_size` up to 100).
- Login, register and token refresh are rate limited to 10/min per client IP. In production
  the counters live in a database cache table so all gunicorn workers share them, and the
  client IP is read from the proxy header (`NUM_PROXIES=1`).

## Testing

- pytest with `freezegun` to control time, so "two minutes passed" is exact.
- Tests run on SQLite locally and on PostgreSQL in GitHub Actions, where the row locks and
  partial indexes behave as in production.

## What I would add for production

- Celery beat (or another scheduler) instead of cron, and Redis for cache and throttling.
- HMAC-signed webhooks and reconciliation with the gateway's status API before expiring a
  recharge.
- Foreign keys from ledger entries to the recharge or billing charge that created them.
- Crediting provider earnings, refunds and a policy for billing the final partial minute.
- Managed Postgres (RDS) with backups, structured logging and monitoring.
