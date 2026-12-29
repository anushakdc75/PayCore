
from datetime import datetime, timezone, timedelta
from uuid import uuid4

from paycore.models.entities import (
    User,
    WebhookDelivery,
    WebhookEvent,
    OutboxEvent,
)
from paycore.webhooks.service import (
    create_endpoint,
    record_event,
    publish_outbox,
    deliver_due,
    decrypt_secret,
)
from paycore.webhooks.signing import sign_payload, verify_signature


def merchant(session):
    user = User(
        email="hook@example.com",
        password_hash="not-a-real-password-hash",
        role="merchant",
    )
    session.add(user)
    session.flush()
    return user


def test_hmac_signature_and_timestamp_window():
    secret, body = b"secret", b'{"ok":true}'
    signature = sign_payload(secret, body, 1000)

    assert verify_signature(secret, body, signature, now=1000)
    assert not verify_signature(secret, body + b" ", signature, now=1000)
    assert not verify_signature(secret, body, signature, now=1400)


def test_secret_is_encrypted_and_endpoint_subscriptions(sqlite_session):
    user = merchant(sqlite_session)

    endpoint, secret = create_endpoint(
        sqlite_session,
        user.id,
        "https://merchant.example/hook",
        ["payment.captured"],
    )

    assert secret.startswith("whsec_")
    assert endpoint.signing_secret_encrypted != secret.encode()
    assert decrypt_secret(endpoint.signing_secret_encrypted) == secret.encode()


def test_outbox_fanout_only_to_subscribed_endpoints(sqlite_session):
    user = merchant(sqlite_session)

    create_endpoint(
        sqlite_session, user.id,
        "https://a.example/hook",
        ["payment.captured"],
    )
    create_endpoint(
        sqlite_session, user.id,
        "https://b.example/hook",
        ["refund.created"],
    )

    record_event(
        sqlite_session,
        "payment.captured",
        "payment_intent",
        uuid4(),
        {"amount": "10"},
    )

    assert publish_outbox(sqlite_session) == 1
    assert sqlite_session.query(WebhookEvent).count() == 1
    assert sqlite_session.query(WebhookDelivery).count() == 1
    assert (
        sqlite_session.query(OutboxEvent)
        .filter(OutboxEvent.published_at.is_not(None))
        .count()
        == 1
    )


def test_successful_delivery_includes_signature(sqlite_session):
    user = merchant(sqlite_session)

    endpoint, secret = create_endpoint(
        sqlite_session,
        user.id,
        "https://a.example/hook",
        ["*"],
    )

    record_event(
        sqlite_session,
        "refund.created",
        "refund",
        uuid4(),
        {"amount": "2.00"},
    )

    publish_outbox(sqlite_session)

    seen = {}

    def sender(url, body, headers):
        seen.update(url=url, body=body, headers=headers)
        return 204

    result = deliver_due(sqlite_session, sender)

    assert result == {"delivered": 1, "retrying": 0, "dead": 0}

    delivery = sqlite_session.query(WebhookDelivery).one()

    assert delivery.status == "delivered"
    assert delivery.attempt_count == 1

    assert verify_signature(
        secret.encode(),
        seen["body"],
        seen["headers"]["X-PayCore-Signature"],
    )


def test_failed_delivery_uses_exponential_backoff(sqlite_session):
    user = merchant(sqlite_session)

    create_endpoint(
        sqlite_session,
        user.id,
        "https://a.example/hook",
        ["*"],
    )

    record_event(
        sqlite_session,
        "payment.captured",
        "payment_intent",
        uuid4(),
        {},
    )

    publish_outbox(sqlite_session)

    now = datetime.now(timezone.utc)

    result = deliver_due(
        sqlite_session,
        lambda *_: 503,
        now=now,
    )

    assert result["retrying"] == 1

    delivery = sqlite_session.query(WebhookDelivery).one()

    assert delivery.status == "retrying"
    assert delivery.attempt_count == 1

    # First retry delay is 2 seconds.
    assert (
        deliver_due(
            sqlite_session,
            lambda *_: 204,
            now=now + timedelta(seconds=1),
        )["delivered"]
        == 0
    )

    # Delivery succeeds when the retry becomes due.
    assert (
        deliver_due(
            sqlite_session,
            lambda *_: 204,
            now=now + timedelta(seconds=2),
        )["delivered"]
        == 1
    )


def test_signature_rejects_wrong_secret():
    body = b'{"payment_id":"123"}'
    correct_secret = b"correct-secret"
    wrong_secret = b"wrong-secret"

    signature = sign_payload(correct_secret, body, 1000)

    assert not verify_signature(
        wrong_secret,
        body,
        signature,
        now=1000,
    )


def test_signature_rejects_malformed_header():
    secret = b"secret"
    body = b'{"ok":true}'

    malformed_signatures = [
        "",
        "invalid",
        "t=abc,v1=123",
        "t=1000",
        "v1=123",
        "t=1000,v1=invalid",
    ]

    for signature in malformed_signatures:
        assert not verify_signature(
            secret,
            body,
            signature,
            now=1000,
        )


def test_delivery_becomes_dead_after_eight_failures(sqlite_session):
    user = merchant(sqlite_session)

    create_endpoint(
        sqlite_session,
        user.id,
        "https://a.example/hook",
        ["*"],
    )

    record_event(
        sqlite_session,
        "payment.captured",
        "payment_intent",
        uuid4(),
        {},
    )

    publish_outbox(sqlite_session)

    now = datetime.now(timezone.utc)
    total_attempts = 0

    # Each retry is executed exactly when it becomes due.
    for attempt in range(1, 9):
        result = deliver_due(
            sqlite_session,
            lambda *_: 503,
            now=now,
        )

        total_attempts += 1

        if attempt < 8:
            assert result["retrying"] == 1
            now += timedelta(seconds=2 ** attempt)
        else:
            assert result["dead"] == 1

    delivery = sqlite_session.query(WebhookDelivery).one()

    assert total_attempts == 8
    assert delivery.status == "dead"
    assert delivery.attempt_count == 8
    assert delivery.last_status_code == 503


def test_disabled_endpoint_is_not_called(sqlite_session):
    user = merchant(sqlite_session)

    endpoint, _ = create_endpoint(
        sqlite_session,
        user.id,
        "https://a.example/hook",
        ["*"],
    )

    record_event(
        sqlite_session,
        "payment.captured",
        "payment_intent",
        uuid4(),
        {},
    )

    publish_outbox(sqlite_session)

    endpoint.enabled = False

    sender_called = False

    def sender(*args):
        nonlocal sender_called
        sender_called = True
        return 200

    result = deliver_due(sqlite_session, sender)

    delivery = sqlite_session.query(WebhookDelivery).one()

    assert result["dead"] == 1
    assert delivery.status == "dead"
    assert delivery.attempt_count == 0
    assert not sender_called


def test_outbox_cannot_publish_same_event_twice(sqlite_session):
    user = merchant(sqlite_session)

    create_endpoint(
        sqlite_session,
        user.id,
        "https://a.example/hook",
        ["*"],
    )

    record_event(
        sqlite_session,
        "payment.captured",
        "payment_intent",
        uuid4(),
        {},
    )

    first_publish = publish_outbox(sqlite_session)

    assert first_publish == 1
    assert sqlite_session.query(WebhookEvent).count() == 1
    assert sqlite_session.query(WebhookDelivery).count() == 1

    second_publish = publish_outbox(sqlite_session)

    assert second_publish == 0
    assert sqlite_session.query(WebhookEvent).count() == 1
    assert sqlite_session.query(WebhookDelivery).count() == 1
