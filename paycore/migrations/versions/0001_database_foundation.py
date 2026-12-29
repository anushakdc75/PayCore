"""Create PayCore relational foundation."""
from alembic import op

from paycore.db.base import Base
from paycore import models  # noqa: F401

revision = "0001_database_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind())
    if op.get_bind().dialect.name == "postgresql":
        op.execute("""
        CREATE FUNCTION paycore_check_entry_currency() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE jc CHAR(3); ac CHAR(3);
        BEGIN
          SELECT currency INTO jc FROM journal_transactions WHERE id=NEW.journal_transaction_id;
          SELECT currency INTO ac FROM accounts WHERE id=NEW.account_id;
          IF jc IS NULL OR ac IS NULL OR NEW.currency <> jc OR NEW.currency <> ac THEN
            RAISE EXCEPTION 'ledger entry currency must match journal and account currency';
          END IF;
          RETURN NEW;
        END; $$;
        CREATE TRIGGER trg_entry_currency BEFORE INSERT OR UPDATE ON ledger_entries
        FOR EACH ROW EXECUTE FUNCTION paycore_check_entry_currency();
        """)
        op.execute("""
        CREATE FUNCTION paycore_guard_posted_entry_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE jid UUID; jstatus VARCHAR(16);
        BEGIN
          jid := COALESCE(NEW.journal_transaction_id, OLD.journal_transaction_id);
          SELECT status INTO jstatus FROM journal_transactions WHERE id=jid;
          IF jstatus IN ('posted','reversed') THEN RAISE EXCEPTION 'entries of a posted journal are immutable'; END IF;
          IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
        END; $$;
        CREATE TRIGGER trg_immutable_posted_entries BEFORE INSERT OR UPDATE OR DELETE ON ledger_entries
        FOR EACH ROW EXECUTE FUNCTION paycore_guard_posted_entry_mutation();
        """)
        op.execute("""
        CREATE FUNCTION paycore_assert_journal_balanced() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE jid UUID; jstatus VARCHAR(16); d NUMERIC(20,4); c NUMERIC(20,4); n BIGINT;
        BEGIN
          IF TG_TABLE_NAME='journal_transactions' THEN jid:=NEW.id;
          ELSE jid:=COALESCE(NEW.journal_transaction_id, OLD.journal_transaction_id); END IF;
          SELECT status INTO jstatus FROM journal_transactions WHERE id=jid;
          IF jstatus IN ('posted','reversed') THEN
            SELECT COUNT(*), COALESCE(SUM(amount) FILTER (WHERE side='debit'),0),
                   COALESCE(SUM(amount) FILTER (WHERE side='credit'),0)
            INTO n,d,c FROM ledger_entries WHERE journal_transaction_id=jid;
            IF n < 2 OR d <> c THEN RAISE EXCEPTION 'posted journal must balance and contain at least two entries'; END IF;
          END IF;
          RETURN NULL;
        END; $$;
        CREATE CONSTRAINT TRIGGER trg_journal_balance_entries AFTER INSERT OR UPDATE OR DELETE ON ledger_entries
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION paycore_assert_journal_balanced();
        CREATE CONSTRAINT TRIGGER trg_journal_balance_header AFTER INSERT OR UPDATE ON journal_transactions
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION paycore_assert_journal_balanced();
        """)
        op.execute("""
        CREATE FUNCTION paycore_guard_journal_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP='DELETE' AND OLD.status IN ('posted','reversed') THEN RAISE EXCEPTION 'posted journal is immutable'; END IF;
          IF TG_OP='UPDATE' THEN
            IF OLD.status IN ('posted','reversed') THEN RAISE EXCEPTION 'posted journal is immutable'; END IF;
            IF OLD.status <> 'draft' OR NEW.status NOT IN ('draft','posted') THEN RAISE EXCEPTION 'invalid journal transition'; END IF;
            IF NEW.status='posted' AND NEW.posted_at IS NULL THEN NEW.posted_at:=now(); END IF;
          END IF;
          IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
        END; $$;
        CREATE TRIGGER trg_journal_immutable BEFORE UPDATE OR DELETE ON journal_transactions
        FOR EACH ROW EXECUTE FUNCTION paycore_guard_journal_mutation();
        """)


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_journal_immutable ON journal_transactions")
        op.execute("DROP TRIGGER IF EXISTS trg_journal_balance_header ON journal_transactions")
        op.execute("DROP TRIGGER IF EXISTS trg_journal_balance_entries ON ledger_entries")
        op.execute("DROP TRIGGER IF EXISTS trg_immutable_posted_entries ON ledger_entries")
        op.execute("DROP TRIGGER IF EXISTS trg_entry_currency ON ledger_entries")
        for fn in ("paycore_guard_journal_mutation", "paycore_assert_journal_balanced",
                   "paycore_guard_posted_entry_mutation", "paycore_check_entry_currency"):
            op.execute(f"DROP FUNCTION IF EXISTS {fn}()")
    Base.metadata.drop_all(bind=op.get_bind())
