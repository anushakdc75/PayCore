# PayCore entity relationship diagram

```mermaid
erDiagram
    USERS ||--o{ CUSTOMERS : owns
    USERS ||--o{ PAYMENT_INTENTS : creates
    CUSTOMERS ||--o{ PAYMENT_INTENTS : associated_with
    PAYMENT_INTENTS ||--o{ PAYMENT_ATTEMPTS : has
    PAYMENT_INTENTS ||--o{ REFUNDS : refunded_by
    USERS ||--o{ ACCOUNTS : owns
    JOURNAL_TRANSACTIONS ||--|{ LEDGER_ENTRIES : contains
    ACCOUNTS ||--o{ LEDGER_ENTRIES : posts_to
    JOURNAL_TRANSACTIONS ||--o| REFUNDS : records
    USERS ||--o{ IDEMPOTENCY_RECORDS : scopes
    USERS ||--o{ WEBHOOK_ENDPOINTS : configures
    WEBHOOK_EVENTS ||--o{ WEBHOOK_DELIVERIES : delivered_as
    WEBHOOK_ENDPOINTS ||--o{ WEBHOOK_DELIVERIES : receives
    USERS ||--o{ AUDIT_LOGS : acts
    JOURNAL_TRANSACTIONS ||--o| JOURNAL_TRANSACTIONS : reverses

    USERS { uuid id PK; string email UK; string role }
    CUSTOMERS { uuid id PK; uuid user_id FK; string external_id }
    PAYMENT_INTENTS { uuid id PK; uuid user_id FK; uuid customer_id FK; decimal amount; string currency; string status }
    PAYMENT_ATTEMPTS { uuid id PK; uuid payment_intent_id FK; int attempt_number; string status }
    ACCOUNTS { uuid id PK; uuid owner_user_id FK; string code UK; string currency; string normal_balance }
    JOURNAL_TRANSACTIONS { uuid id PK; string reference_type; uuid reference_id; string currency; string status }
    LEDGER_ENTRIES { uuid id PK; uuid journal_transaction_id FK; uuid account_id FK; string side; decimal amount }
    REFUNDS { uuid id PK; uuid payment_intent_id FK; decimal amount; string status }
    IDEMPOTENCY_RECORDS { uuid id PK; uuid user_id FK; string idempotency_key; string request_fingerprint }
    WEBHOOK_ENDPOINTS { uuid id PK; uuid user_id FK; string url }
    WEBHOOK_EVENTS { uuid id PK; string event_type; uuid aggregate_id }
    WEBHOOK_DELIVERIES { uuid id PK; uuid event_id FK; uuid endpoint_id FK; string status }
    AUDIT_LOGS { uuid id PK; uuid actor_user_id FK; string action; uuid resource_id }
```
