# PayCore architecture

```mermaid
flowchart LR
  C[Merchant Client] --> API[FastAPI API]
  API --> AUTH[JWT / API-key auth]
  API --> PG[(PostgreSQL)]
  API --> LEDGER[Double-entry ledger]
  API --> OUTBOX[Transactional outbox]
  OUTBOX --> W[Webhook worker]
  W --> R[(Redis lease / rate limit)]
  W --> EXT[Merchant webhook endpoint]
  API --> PAYOUT[Merchant payout lifecycle]
  PAYOUT --> LEDGER
  API --> REC[Reconciliation imports]
```

## Transaction boundaries
- Payment state changes, payment attempts, ledger capture journals and outbox events share a database transaction where implemented by the payment service.
- Refund state changes and refund journals share one transaction.
- Payout creation reserves merchant payable balance with a balanced journal; payout failure/cancellation releases the reserve using a compensating journal.
- Idempotency uniqueness is enforced in PostgreSQL. Redis is not the source of truth for financial mutations.

## Accounting model
- Capture: debit processor clearing; credit merchant payable.
- Refund: debit merchant payable; credit processor clearing.
- Processing fee: debit merchant payable; credit processing-fee revenue.
- Payout initiation: debit merchant payable; credit processor clearing.
- Won dispute: reverse the chargeback reserve. Lost disputes retain the reserve pending external settlement/accounting finalization.

All journal amounts are Decimal/Numeric, single-currency and balanced. Posted entries are immutable; corrections are compensating journals.
