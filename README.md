# Wallet-based per-minute session billing

[![tests](https://github.com/DeepakKohlii/wallet-billing/actions/workflows/tests.yml/badge.svg)](https://github.com/DeepakKohlii/wallet-billing/actions/workflows/tests.yml)

Django + DRF backend for paid 1:1 consultations: a prepaid wallet with a mock recharge flow,
a session state machine, per-minute billing and automatic termination when the wallet runs
out.

**Live API:** https://wallet.32-237-74-138.sslip.io (Swagger UI at
[/api/docs/](https://wallet.32-237-74-138.sslip.io/api/docs/))

- [API reference with request and response examples](docs/API.md)
- [Postman collection](postman/) for the live and local servers
- [Implementation decisions](docs/DECISIONS.md)
- [State machine, billing flow and ER diagrams](docs/diagrams.md)

## Stack

Python 3.12, Django 5.1, Django REST Framework, PostgreSQL (SQLite works for local
development), JWT auth (simplejwt), drf-spectacular (Swagger), pytest + freezegun.

## Running locally

```bash
git clone https://github.com/DeepakKohlii/wallet-billing.git
cd wallet-billing
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Open http://localhost:8000/api/docs/.

This uses SQLite by default. To use PostgreSQL, set `DATABASE_URL` before running:

```bash
export DATABASE_URL=postgres://postgres:postgres@localhost:5432/wallet_billing
```

### With Docker

```bash
docker compose up --build
```

Starts PostgreSQL 16 and the app on http://localhost:8000/api/docs/, running migrations on
start.

## Running the tests

```bash
pytest
```

Against PostgreSQL:

```bash
DATABASE_URL=postgres://postgres:postgres@localhost:5432/wallet_billing pytest
```

GitHub Actions runs the suite against PostgreSQL on every push.

### Required scenarios

| Scenario from the assignment | Test |
|---|---|
| Less than 5 minutes of balance cannot start | `apps/consultations/tests/test_state_machine.py::test_insufficient_balance_cannot_start` |
| Happy path: recharge, create, accept, start, bill 2 minutes, end | `apps/consultations/tests/test_billing.py::test_happy_path_recharge_to_end` |
| Balance runs out during a session | `apps/consultations/tests/test_billing.py::test_balance_runs_out_ends_session` |
| Invalid transition returns 400 | `apps/consultations/tests/test_state_machine.py::test_end_before_start_returns_400` |
| Duplicate recharge callback credits once | `apps/wallet/tests/test_recharge.py::test_duplicate_success_callback_credits_only_once` |
| Duplicate billing for the same minute | `apps/consultations/tests/test_billing.py::test_duplicate_billing_same_minute_charges_once` |

## Trying the API in Swagger

1. Register a provider: `POST /api/auth/register/` with
   `{"username": "dr_bob", "password": "Str0ngPass!", "role": "PROVIDER", "per_minute_rate": "50"}`.
2. Register a user the same way with `"role": "USER"` and no rate.
3. `POST /api/auth/login/`, copy `access`, click **Authorize** and paste it.
4. Recharge: `POST /api/wallet/recharges/` with `{"amount": "500"}` and copy the `reference`.
5. Complete it as the gateway: `POST /api/wallet/recharges/callback/` with header
   `X-Webhook-Secret: dev-webhook-secret` and `{"reference": "...", "status": "success"}`.
   On the live server use `wallet-demo-webhook-secret` (see [the note below](#live-demo-webhook-secret)).
6. `POST /api/consultations/`, then `/{id}/assign/` with `{"provider_id": ...}`.
7. Log in as the provider and `POST /{id}/accept/`.
8. Back as the user: `POST /{id}/start/`, wait a minute, `POST /{id}/bill/`, then `/{id}/end/`.

## Postman

1. Import `postman/wallet-billing.postman_collection.json`.
2. Import `postman/production.postman_environment.json` (live server) or
   `postman/local.postman_environment.json` (`http://localhost:8000`) and select it.
3. Both environments already contain the right `webhookSecret`.
4. Run the folders in order, or the whole collection with the Collection Runner. Tokens, ids and
   the recharge reference are saved automatically, and each request checks its own response.

The collection covers every endpoint: auth, wallet, recharge with an idempotent retry and a
duplicate callback, the full consultation lifecycle, an invalid transition and error cases.

## Endpoints

Full details and examples are in [docs/API.md](docs/API.md).

| Method | Path | Who | Purpose |
|---|---|---|---|
| POST | `/api/auth/register/` | anyone | create a USER or PROVIDER |
| POST | `/api/auth/login/` | anyone | get access and refresh tokens |
| POST | `/api/auth/token/refresh/` | anyone | new access token |
| GET, PATCH | `/api/auth/me/` | any | profile; providers update their rate |
| GET | `/api/auth/providers/` | any | providers available to book |
| GET | `/api/wallet/` | any | current balance |
| GET | `/api/wallet/transactions/` | any | own ledger |
| GET, POST | `/api/wallet/recharges/` | any | list or initiate (optional `Idempotency-Key` header) |
| POST | `/api/wallet/recharges/callback/` | gateway | mock webhook, needs `X-Webhook-Secret` |
| GET, POST | `/api/consultations/` | any / user | list own, create |
| GET | `/api/consultations/{id}/` | participants | detail |
| POST | `/api/consultations/{id}/assign/` | user | pick a provider |
| POST | `/api/consultations/{id}/accept/` | provider | accept |
| POST | `/api/consultations/{id}/start/` | user | start, needs 5 minutes of balance |
| POST | `/api/consultations/{id}/bill/` | participants | bill elapsed full minutes |
| POST | `/api/consultations/{id}/end/` | participants | end |
| POST | `/api/consultations/{id}/cancel/` | participants | cancel before start |

Errors always look like `{"detail": "...", "code": "..."}` (plus `errors` for invalid input).

## Periodic jobs

Billing can be triggered through the API, and these commands are meant for a scheduler:

```bash
python manage.py bill_active_consultations   # every minute
python manage.py expire_pending_recharges    # every few minutes
```

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | SQLite file | database connection |
| `DJANGO_SECRET_KEY` | dev key | also signs JWTs |
| `DJANGO_DEBUG` | `1` | set `0` in production |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | comma separated |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | empty | e.g. `https://your-host` |
| `RECHARGE_WEBHOOK_SECRET` | `dev-webhook-secret` | callback secret |
| `RECHARGE_EXPIRY_MINUTES` | `30` | pending recharge lifetime |
| `AUTH_THROTTLE_RATE` | `10/min` | login/register/refresh limit |
| `DJANGO_CACHE_TABLE` | unset | database cache table (shared throttle counters) |
| `DJANGO_NUM_PROXIES` | `0` | proxies in front of the app |

## Project layout

```
config/                settings and root urls
apps/accounts/         custom user with role, JWT endpoints
apps/wallet/           wallet, ledger, recharges, webhook
apps/consultations/    sessions, state machine, billing, management commands
apps/common/           permissions, pagination, error handler
docs/                  API reference, decisions and diagrams
postman/               Postman collection and environments
```

## Deployment

The live instance runs `docker-compose.prod.yml` (gunicorn + PostgreSQL) behind Caddy for
HTTPS, with the two commands above in cron. Secrets come from a server-side `.env`; see
`.env.example` for the keys.

### Live demo webhook secret

The live server accepts `X-Webhook-Secret: wallet-demo-webhook-secret`. It is published on
purpose so reviewers can play the payment gateway and run the whole flow (a session cannot
start without a recharged wallet). It only moves demo money on a demo server. The application
reads the secret from `RECHARGE_WEBHOOK_SECRET` and compares it in constant time; a real
deployment would keep it private and verify an HMAC signature from the gateway instead.

## Use of AI tools

I used Claude while building this for scaffolding, writing and reviewing code and tests, drafting these docs and setting up the deployment. I made the design decisions, reviewed every change, and tested the APIs through Swagger and against the live deployment.
