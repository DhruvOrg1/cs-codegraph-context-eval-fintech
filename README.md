# NeoBank

NeoBank is a backend service for a digital bank: customer accounts, a
double-entry ledger, internal and external transfers, card issuance and
authorization, consumer lending with real amortization math, a rules-based
fraud and risk engine, KYC/compliance workflows, statement generation, and
admin audit logging — built as a typed, layered FastAPI/Python application for
use as a realistic, production-shaped code sample.

## Layout

```
neobank/
  config.py       App and database configuration.
  db/             Connection pooling shared by every domain's repository layer.
  models/         Cross-cutting data classes shared by multiple domains (e.g. Customer).
  utils/          Logging, validation, pagination helpers.
  workers/        Background jobs (interest accrual) outside the request/response cycle.
  api/            FastAPI application entrypoint; wires every domain's router together.

  ledger/         Double-entry bookkeeping engine: entries, postings, balances, idempotency.
  accounts/       Account lifecycle: open/freeze/close, balances, holds.
  payments/       Internal and external transfers, as a state machine with idempotency keys.
  cards/          Card issuance, authorization holds, spending limits.
  lending/        Loan origination, amortization scheduling, underwriting, repayments.
  fraud/          Rules-based risk scoring engine and fraud case management.
  compliance/     KYC verification workflow, watchlist screening, SAR filing stub.
  statements/     Monthly statement generation and transaction history.
  notifications/  Customer-facing alerts (reference implementation logs only).
  audit/          Admin action audit trail.

tests/            Unit tests for the domains above.
```

## Running locally

```bash
pip install -r requirements.txt
python -m neobank.api.app
```

## Conventions

- Every repository method that acquires a pooled connection documents who is
  responsible for releasing it back to the pool.
- All money amounts are integer cents, never floats.
- The ledger is the single source of truth for balances: every domain that
  moves money does so by asking `ledger.posting_engine` to post entries, never
  by writing to an account's balance directly.
- Every mutating operation that can be retried (transfers, card authorizations,
  loan disbursements) accepts an idempotency key.
