# Diagrams

## Consultation state machine

Every transition lives in one table (`TRANSITIONS` in `apps/consultations/services.py`).
Anything not drawn here is rejected with `400 invalid_transition`.

```mermaid
stateDiagram-v2
    [*] --> unassigned: user creates
    unassigned --> assigned: assign (user picks provider)
    assigned --> accepted_by_provider: accept (assigned provider)
    accepted_by_provider --> in_progress: start (user, balance at least 5 x rate, rate locked)
    in_progress --> completed: end (user or provider)
    in_progress --> completed: auto end (system, insufficient balance)

    unassigned --> cancelled: cancel
    assigned --> cancelled: cancel
    accepted_by_provider --> cancelled: cancel

    completed --> [*]
    cancelled --> [*]
```

| Action | Who | From | To | Extra checks |
|---|---|---|---|---|
| assign | user who booked | unassigned | assigned | provider exists, is active and has a rate |
| accept | assigned provider | assigned | accepted_by_provider | |
| start | user who booked | accepted_by_provider | in_progress | balance >= 5 x rate, user and provider not already in a live session |
| end | user or provider | in_progress | completed | bills remaining full minutes first |
| bill (auto end) | system | in_progress | completed | wallet cannot cover the next minute |
| cancel | user or provider | unassigned / assigned / accepted_by_provider | cancelled | |

`ended_by` is `user`, `provider` or `system`; `end_reason` is `user_ended`,
`provider_ended`, `insufficient_balance` or `cancelled`.

## Billing flow

```mermaid
flowchart TD
    A[bill called: cron every minute, POST /bill/, or end] --> B[lock consultation row]
    B --> C{status in_progress?}
    C -- no --> X[400 invalid_transition]
    C -- yes --> D["elapsed = (now - started_at) // 60"]
    D --> E{any unbilled full minute left?}
    E -- yes --> F[debit wallet, locked]
    F -- ok --> G[insert BillingCharge minute N<br/>unique per consultation + minute]
    G --> E
    F -- insufficient --> H
    E -- no --> H{balance below rate?}
    H -- yes --> I[completed, ended_by=system,<br/>end_reason=insufficient_balance]
    H -- no --> J[stay in_progress]
```

## ER diagram

```mermaid
erDiagram
    USER ||--|| WALLET : owns
    USER ||--o{ RECHARGE : initiates
    USER ||--o{ CONSULTATION : "books (user)"
    USER |o--o{ CONSULTATION : "serves (provider)"
    WALLET ||--o{ WALLET_TRANSACTION : records
    CONSULTATION ||--o{ BILLING_CHARGE : "charged per minute"

    USER {
        bigint id PK
        string username
        string role "USER | PROVIDER"
        decimal per_minute_rate "providers only, > 0"
    }
    WALLET {
        bigint id PK
        bigint user_id FK "unique"
        decimal balance "CHECK >= 0"
    }
    WALLET_TRANSACTION {
        bigint id PK
        bigint wallet_id FK
        string txn_type "CREDIT | DEBIT"
        decimal amount "CHECK > 0"
        decimal balance_after
        string description
    }
    RECHARGE {
        bigint id PK
        bigint user_id FK
        decimal amount "CHECK > 0"
        string reference "unique"
        string idempotency_key "unique per user"
        string status "pending | success | failed"
        datetime completed_at
    }
    CONSULTATION {
        bigint id PK
        bigint user_id FK
        bigint provider_id FK "nullable"
        string status
        decimal per_minute_rate "locked at start"
        datetime started_at
        datetime ended_at
        string ended_by
        string end_reason
        int billed_minutes
        decimal total_billed
        int duration_seconds
    }
    BILLING_CHARGE {
        bigint id PK
        bigint consultation_id FK
        int minute_number "unique with consultation"
        decimal amount
    }
```

Database constraints that back the business rules:

| Constraint | Rule it enforces |
|---|---|
| `wallet_balance_non_negative` | wallet balance never goes below zero |
| `one_active_consultation_per_user` (partial unique, status = in_progress) | a user has at most one live session |
| `one_active_consultation_per_provider` (partial unique, status = in_progress) | a provider is in at most one live session |
| `one_charge_per_minute` (unique consultation + minute_number) | the same minute is never billed twice |
| `recharge.reference` unique, `unique_recharge_idempotency_key` | one recharge per reference / per client retry key |
| positive amount and rate checks | no zero or negative money values |
