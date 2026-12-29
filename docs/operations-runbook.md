# Operations runbook

## Local startup
1. Copy `.env.example` to `.env` and replace all secrets.
2. Run `docker compose up --build`.
3. Check `GET /health`, `GET /ready`, and `GET /metrics`.
4. Open `/docs` for interactive OpenAPI documentation.

## Worker
- Compose runs `python -m paycore.webhooks.worker` as a separate service.
- One-shot diagnostics: `docker compose run --rm worker python -m paycore.webhooks.worker --once`.
- Worker failures are logged and polling continues. Delivery is at-least-once; receivers must deduplicate event IDs.
- Redis worker lease reduces duplicate worker polling; PostgreSQL row locks and delivery state remain authoritative.

## Database changes
- Migrations run on API container startup. For a controlled release, run `alembic upgrade head` as a one-off release job before rolling out API replicas.
- Back up PostgreSQL before migration. Do not edit posted ledger entries manually.
- Restore corrections through compensating journals.

## Security checklist before production
- Set unique JWT_SECRET, POSTGRES_PASSWORD and dedicated webhook encryption key management.
- Terminate TLS at a trusted ingress; restrict database/Redis network access.
- Configure outbound webhook destination allowlists and SSRF protection before accepting arbitrary endpoint URLs.
- Replace simulated payment methods with a certified processor integration; never collect/store PAN or CVV.
- Configure secrets manager/KMS, backups, alerting, log retention, rate-limit monitoring and incident response.
- Review privacy, PCI DSS, applicable payment regulations, and processor contracts.

## Load probe
`python scripts/load_test.py --url http://127.0.0.1:8000/health --requests 500 --concurrency 25`.
This is a basic HTTP latency probe, not a substitute for a production workload model.
