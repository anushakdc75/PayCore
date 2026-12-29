# PayCore

PayCore is a portfolio-grade payment infrastructure simulation built with **FastAPI, SQLAlchemy 2, Alembic, SQLite (local development), and a Next.js + TypeScript dashboard**. It demonstrates payment intent lifecycles, idempotent mutations, double-entry accounting, refunds, webhook delivery, reconciliation, payouts, disputes, API keys, and operational observability.

> **Important:** PayCore is a learning/demo system. Payment methods are simulated (`pm_sim_*`). It does not connect to card networks, banks, UPI rails, or move real money. Do not use it to process real customer funds or card data.

## What's included

- FastAPI API with JWT authentication and merchant-scoped resources.
- Payment intent state machine with simulated confirmation, capture, cancellation and refunds.
- Transactional idempotency records and a double-entry ledger.
- Webhook outbox, timestamped HMAC-SHA256 signatures, retries and dead-letter state.
- Customers, reconciliation imports, disputes, payouts, API keys, audit events and metrics.
- Alembic migrations and automated tests.
- A responsive merchant dashboard with overview, payments, customers, ledger, payouts, disputes, webhooks and API-key management.

## Requirements

- Python 3.12+
- Node.js 20.9+ and npm (for the dashboard)
- SQLite is included with Python. PostgreSQL and Redis are optional infrastructure for later integration testing/deployment.

## Backend setup (Windows CMD)

```cmd
python -m venv venv
venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -e ".[dev]"
copy .env.example .env
```

Edit `.env` and set `JWT_SECRET` to a unique random value of at least 32 characters. Never commit `.env` or share it. For local SQLite, keep:

```dotenv
ENVIRONMENT=development
DATABASE_URL=sqlite+pysqlite:///./paycore_local.db
REDIS_RATE_LIMIT_ENABLED=false
```

Apply migrations and run the API:

```cmd
alembic upgrade head
python -m uvicorn paycore.main:app --reload
```

- API docs: http://127.0.0.1:8000/docs
- Health: http://127.0.0.1:8000/health
- Readiness: http://127.0.0.1:8000/ready

Register a merchant at `POST /v1/auth/register`, then sign in at `POST /v1/auth/login`. The dashboard supports registration and login too.

## Dashboard setup

Open a second terminal:

```cmd
cd frontend
copy .env.local.example .env.local
npm install
npm run dev
```

Open http://localhost:3000. The Next.js server proxies `/backend/*` requests to the FastAPI URL configured by `PAYCORE_API_URL` (default `http://127.0.0.1:8000`), avoiding browser-side CORS configuration for local development.

The dashboard uses the existing authenticated API. It does not contain a separate mock backend. Where transaction history is sparse, the overview chart explicitly labels its trend as illustrative.

## Tests and quality checks

From the project root:

```cmd
python -m pytest -q
ruff check paycore scripts webhook_receiver.py replay_webhook.py
```

PostgreSQL integration tests are skipped unless `TEST_POSTGRES_URL` points to a dedicated disposable PostgreSQL test database. Do not point tests at a production database.

## Main API resources

| Resource | Routes |
|---|---|
| Authentication | `/v1/auth/register`, `/v1/auth/login`, `/v1/auth/me` |
| Payments | `/v1/payments` and payment action subroutes |
| Customers | `/v1/customers` |
| Ledger | `/v1/ledger/statement?currency=INR` |
| Refunds | `/v1/payments/{payment_id}/refunds` |
| Webhooks | `/v1/webhook-endpoints` |
| Reconciliation | `/v1/reconciliation/imports` |
| Payouts | `/v1/payouts` |
| Disputes | `/v1/disputes` |
| API keys | `/v1/api-keys` |
| Operations | `/health`, `/ready`, `/metrics` |

## Security notes and production gaps

This repository is **not production-ready for real payment processing**. Before any production use, it needs independent security review and, at minimum:

- Real payment processor integration and compliance scope assessment (PCI DSS where applicable); never collect PAN/CVV in this app.
- Managed PostgreSQL, backups, restore drills, migration rehearsal and concurrency tests.
- A dedicated webhook encryption key/KMS rather than deriving it from the JWT signing secret; planned key rotation with re-encryption of stored endpoint secrets.
- Durable worker orchestration, atomic receiver-side business processing, webhook delivery observability and replay controls.
- Distributed rate limiting and explicit policy for Redis outages.
- CSRF/session strategy appropriate to deployment, MFA, refresh-token rotation/revocation, login throttling and security headers review.
- HTTPS, secrets manager, least-privilege database credentials, alerting, audit retention and incident response procedures.
- Load, fault-injection, race-condition and disaster-recovery testing.

The dashboard stores the short-lived access token in `sessionStorage` for this local demo. A production deployment should use a reviewed secure session design (for example, an HttpOnly, Secure, SameSite cookie behind a same-origin backend-for-frontend) and a strict CSP.

## Project structure

```text
paycore/       FastAPI application, domain services, models, migrations and tests
frontend/      Next.js merchant dashboard
scripts/       Developer utilities and load-test helper
docs/          Architecture, ERD and operations notes
```

## License

Add a license before distributing this repository publicly.
