-- PayCore initial PostgreSQL schema (UUID identifiers, exact decimal money).
-- Apply through Alembic in the application; this file is the reviewed schema reference.
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email VARCHAR(320) NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role VARCHAR(32) NOT NULL DEFAULT 'merchant' CHECK (role IN ('admin','merchant','support','auditor')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE customers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    external_id VARCHAR(128),
    email VARCHAR(320),
    name VARCHAR(200),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (user_id, external_id)
);
CREATE INDEX ix_customers_user_created ON customers(user_id, created_at DESC);

CREATE TABLE payment_intents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    customer_id UUID REFERENCES customers(id) ON DELETE RESTRICT,
    amount NUMERIC(20,4) NOT NULL CHECK (amount > 0),
    currency CHAR(3) NOT NULL CHECK (currency = upper(currency)),
    status VARCHAR(32) NOT NULL CHECK (status IN ('created','requires_confirmation','authorized','captured','partially_refunded','refunded','failed','canceled')),
    capture_method VARCHAR(16) NOT NULL DEFAULT 'automatic' CHECK (capture_method IN ('automatic','manual')),
    description TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    version INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_payment_intents_user_created ON payment_intents(user_id, created_at DESC);
CREATE INDEX ix_payment_intents_customer_created ON payment_intents(customer_id, created_at DESC);
CREATE INDEX ix_payment_intents_status_created ON payment_intents(status, created_at);

CREATE TABLE payment_attempts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    payment_intent_id UUID NOT NULL REFERENCES payment_intents(id) ON DELETE RESTRICT,
    attempt_number SMALLINT NOT NULL CHECK (attempt_number > 0),
    provider_reference VARCHAR(128),
    status VARCHAR(24) NOT NULL CHECK (status IN ('initiated','authorized','captured','failed','canceled')),
    failure_code VARCHAR(64),
    failure_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(payment_intent_id, attempt_number),
    UNIQUE(provider_reference)
);

CREATE TABLE accounts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_user_id UUID REFERENCES users(id) ON DELETE RESTRICT,
    code VARCHAR(64) NOT NULL UNIQUE,
    name VARCHAR(160) NOT NULL,
    account_type VARCHAR(24) NOT NULL CHECK (account_type IN ('asset','liability','equity','revenue','expense')),
    normal_balance VARCHAR(6) NOT NULL CHECK (normal_balance IN ('debit','credit')),
    currency CHAR(3) NOT NULL CHECK (currency = upper(currency)),
    is_system BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_accounts_owner_currency ON accounts(owner_user_id, currency);

CREATE TABLE journal_transactions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    reference_type VARCHAR(40) NOT NULL,
    reference_id UUID NOT NULL,
    description TEXT NOT NULL,
    currency CHAR(3) NOT NULL CHECK (currency = upper(currency)),
    status VARCHAR(16) NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','posted','reversed')),
    reversal_of_id UUID REFERENCES journal_transactions(id) ON DELETE RESTRICT,
    posted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(reference_type, reference_id),
    CHECK (reversal_of_id IS NULL OR reversal_of_id <> id)
);
CREATE INDEX ix_journal_reference ON journal_transactions(reference_type, reference_id);
CREATE INDEX ix_journal_created ON journal_transactions(created_at DESC);

CREATE TABLE ledger_entries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    journal_transaction_id UUID NOT NULL REFERENCES journal_transactions(id) ON DELETE RESTRICT,
    account_id UUID NOT NULL REFERENCES accounts(id) ON DELETE RESTRICT,
    side VARCHAR(6) NOT NULL CHECK (side IN ('debit','credit')),
    amount NUMERIC(20,4) NOT NULL CHECK (amount > 0),
    currency CHAR(3) NOT NULL CHECK (currency = upper(currency)),
    description TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_ledger_account_created ON ledger_entries(account_id, created_at DESC);
CREATE INDEX ix_ledger_journal ON ledger_entries(journal_transaction_id);

CREATE TABLE refunds (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    payment_intent_id UUID NOT NULL REFERENCES payment_intents(id) ON DELETE RESTRICT,
    amount NUMERIC(20,4) NOT NULL CHECK (amount > 0),
    currency CHAR(3) NOT NULL CHECK (currency = upper(currency)),
    status VARCHAR(16) NOT NULL CHECK (status IN ('pending','succeeded','failed','canceled')),
    reason VARCHAR(64),
    journal_transaction_id UUID UNIQUE REFERENCES journal_transactions(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_refunds_payment ON refunds(payment_intent_id, created_at);

CREATE TABLE idempotency_records (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    idempotency_key VARCHAR(255) NOT NULL,
    operation VARCHAR(80) NOT NULL,
    request_fingerprint CHAR(64) NOT NULL,
    response_status SMALLINT,
    response_body JSONB,
    resource_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ,
    UNIQUE(user_id, idempotency_key)
);
CREATE INDEX ix_idempotency_expiry ON idempotency_records(expires_at) WHERE expires_at IS NOT NULL;

CREATE TABLE webhook_endpoints (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    url TEXT NOT NULL,
    signing_secret_encrypted BYTEA NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    subscribed_events TEXT[] NOT NULL DEFAULT ARRAY[]::text[],
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_webhook_endpoints_user ON webhook_endpoints(user_id);

CREATE TABLE webhook_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    event_type VARCHAR(100) NOT NULL,
    aggregate_type VARCHAR(64) NOT NULL,
    aggregate_id UUID NOT NULL,
    payload JSONB NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(event_type, aggregate_type, aggregate_id, id)
);
CREATE INDEX ix_webhook_events_aggregate ON webhook_events(aggregate_type, aggregate_id, occurred_at);

CREATE TABLE webhook_deliveries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    event_id UUID NOT NULL REFERENCES webhook_events(id) ON DELETE RESTRICT,
    endpoint_id UUID NOT NULL REFERENCES webhook_endpoints(id) ON DELETE RESTRICT,
    status VARCHAR(16) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','delivering','succeeded','failed')),
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_status_code SMALLINT,
    last_error TEXT,
    delivered_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(event_id, endpoint_id)
);
CREATE INDEX ix_webhook_deliveries_due ON webhook_deliveries(status, next_attempt_at) WHERE status IN ('pending','failed');

CREATE TABLE audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_user_id UUID REFERENCES users(id) ON DELETE RESTRICT,
    action VARCHAR(100) NOT NULL,
    resource_type VARCHAR(64) NOT NULL,
    resource_id UUID,
    request_id VARCHAR(128),
    ip_address INET,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_audit_resource ON audit_logs(resource_type, resource_id, created_at DESC);
CREATE INDEX ix_audit_actor ON audit_logs(actor_user_id, created_at DESC);

-- Transactional outbox: committed in the same transaction as the domain change.
CREATE TABLE outbox_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    topic VARCHAR(120) NOT NULL,
    aggregate_type VARCHAR(64) NOT NULL,
    aggregate_id UUID NOT NULL,
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    published_at TIMESTAMPTZ,
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    UNIQUE(topic, aggregate_type, aggregate_id, id)
);
CREATE INDEX ix_outbox_unpublished ON outbox_events(created_at) WHERE published_at IS NULL;

-- Enforce that each entry uses the currency of both its journal and account.
CREATE FUNCTION paycore_check_entry_currency() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE journal_currency CHAR(3); account_currency CHAR(3);
BEGIN
    SELECT currency INTO journal_currency FROM journal_transactions WHERE id = NEW.journal_transaction_id;
    SELECT currency INTO account_currency FROM accounts WHERE id = NEW.account_id;
    IF journal_currency IS NULL OR account_currency IS NULL OR NEW.currency <> journal_currency OR NEW.currency <> account_currency THEN
        RAISE EXCEPTION 'ledger entry currency must match journal and account currency';
    END IF;
    RETURN NEW;
END; $$;
CREATE TRIGGER trg_entry_currency BEFORE INSERT OR UPDATE ON ledger_entries
FOR EACH ROW EXECUTE FUNCTION paycore_check_entry_currency();

-- Posted journals are immutable: correct them with a new reversing journal.
CREATE FUNCTION paycore_guard_posted_entry_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE journal_id UUID; journal_status VARCHAR(16);
BEGIN
    journal_id := COALESCE(NEW.journal_transaction_id, OLD.journal_transaction_id);
    SELECT status INTO journal_status FROM journal_transactions WHERE id = journal_id;
    IF journal_status IN ('posted','reversed') THEN
        RAISE EXCEPTION 'entries of a posted journal are immutable';
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
END; $$;
CREATE TRIGGER trg_immutable_posted_entries BEFORE INSERT OR UPDATE OR DELETE ON ledger_entries
FOR EACH ROW EXECUTE FUNCTION paycore_guard_posted_entry_mutation();

-- Deferred aggregate invariant: every posted journal balances at transaction commit.
CREATE FUNCTION paycore_assert_journal_balanced() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE target_id UUID; journal_status VARCHAR(16); debits NUMERIC(20,4); credits NUMERIC(20,4); entry_count BIGINT;
BEGIN
    target_id := CASE WHEN TG_TABLE_NAME = 'journal_transactions' THEN NEW.id ELSE COALESCE(NEW.journal_transaction_id, OLD.journal_transaction_id) END;
    SELECT status INTO journal_status FROM journal_transactions WHERE id = target_id;
    IF journal_status IN ('posted','reversed') THEN
        SELECT COUNT(*), COALESCE(SUM(amount) FILTER (WHERE side='debit'),0), COALESCE(SUM(amount) FILTER (WHERE side='credit'),0)
        INTO entry_count, debits, credits FROM ledger_entries WHERE journal_transaction_id = target_id;
        IF entry_count < 2 OR debits <> credits THEN
            RAISE EXCEPTION 'posted journal % must have at least two entries and equal debits/credits (debits %, credits %)', target_id, debits, credits;
        END IF;
    END IF;
    RETURN NULL;
END; $$;
CREATE CONSTRAINT TRIGGER trg_journal_balance_from_entries AFTER INSERT OR UPDATE OR DELETE ON ledger_entries
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION paycore_assert_journal_balanced();
CREATE CONSTRAINT TRIGGER trg_journal_balance_from_journal AFTER INSERT OR UPDATE ON journal_transactions
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION paycore_assert_journal_balanced();

-- A posted journal's header cannot be altered or deleted. Status may only move draft -> posted.
CREATE FUNCTION paycore_guard_journal_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' AND OLD.status IN ('posted','reversed') THEN
        RAISE EXCEPTION 'posted journal is immutable';
    END IF;
    IF TG_OP = 'UPDATE' THEN
        IF OLD.status IN ('posted','reversed') THEN RAISE EXCEPTION 'posted journal is immutable'; END IF;
        IF OLD.status <> 'draft' OR NEW.status NOT IN ('draft','posted') THEN
            RAISE EXCEPTION 'invalid journal status transition';
        END IF;
        IF NEW.status = 'posted' AND NEW.posted_at IS NULL THEN NEW.posted_at := now(); END IF;
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
END; $$;
CREATE TRIGGER trg_journal_immutable BEFORE UPDATE OR DELETE ON journal_transactions
FOR EACH ROW EXECUTE FUNCTION paycore_guard_journal_mutation();
