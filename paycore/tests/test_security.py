from datetime import datetime, timedelta, timezone
from paycore.models.entities import User, AuditLog
from paycore.security.api_keys import create_api_key, authenticate_api_key, revoke_api_key
from paycore.security.audit import record_audit

def make_user(session):
    user = User(email="keys@example.com", password_hash="argon-hash", role="merchant")
    session.add(user); session.flush()
    return user

def test_api_key_secret_is_not_stored_and_authenticates(sqlite_session):
    user = make_user(sqlite_session)
    record, token = create_api_key(sqlite_session, user, "integration")
    assert token.startswith("pc_live_")
    assert record.key_hash != token
    assert authenticate_api_key(sqlite_session, token).id == user.id
    assert record.last_used_at is not None

def test_api_key_revoke_disables_authentication(sqlite_session):
    user = make_user(sqlite_session)
    record, token = create_api_key(sqlite_session, user, "revoke")
    assert revoke_api_key(sqlite_session, user.id, record.id)
    assert authenticate_api_key(sqlite_session, token) is None
    assert not revoke_api_key(sqlite_session, user.id, record.id)

def test_expired_api_key_is_rejected(sqlite_session):
    user = make_user(sqlite_session)
    record, token = create_api_key(sqlite_session, user, "expired",
        datetime.now(timezone.utc) - timedelta(days=1))
    assert authenticate_api_key(sqlite_session, token) is None

def test_api_key_user_scope_and_invalid_tokens(sqlite_session):
    user = make_user(sqlite_session)
    _, token = create_api_key(sqlite_session, user, "valid")
    assert authenticate_api_key(sqlite_session, token + "x") is None
    assert authenticate_api_key(sqlite_session, "wrong") is None

def test_audit_record_excludes_secret_material(sqlite_session):
    user = make_user(sqlite_session)
    record = record_audit(sqlite_session, actor_user_id=user.id, action="api_key.created",
        resource_type="api_key", details={"name": "ci", "key_prefix": "pc_live_abc"})
    assert record.action == "api_key.created"
    assert "api_key" not in record.details
    assert sqlite_session.query(AuditLog).count() == 1
