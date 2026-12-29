
import uuid
import json
import urllib.request
import urllib.error

from paycore.db.session import SessionLocal
from paycore.models.entities import WebhookEvent, WebhookEndpoint
from paycore.webhooks.service import decrypt_secret
from paycore.webhooks.signing import sign_payload

ENDPOINT_ID = uuid.UUID(
    "70271a80-edb7-4144-af35-9645edac49b3"
)

EVENT_ID = uuid.UUID(
    "19803619-1768-46a4-8bfc-aab25c4b7a9f"
)

session = SessionLocal()

try:
    endpoint = session.get(WebhookEndpoint, ENDPOINT_ID)
    event = session.get(WebhookEvent, EVENT_ID)

    if endpoint is None:
        raise RuntimeError("Webhook endpoint not found")

    if event is None:
        raise RuntimeError("Webhook event not found")

    if not endpoint.enabled:
        raise RuntimeError("Webhook endpoint is disabled")

    # Recover the secret in memory. Never print it.
    secret = decrypt_secret(endpoint.signing_secret_encrypted)

    # Match PayCore's exact JSON serialization.
    body = json.dumps(
        event.payload,
        separators=(",", ":"),
        sort_keys=True,
        ensure_ascii=False,
    ).encode("utf-8")

finally:
    session.close()

print("Existing endpoint and event loaded.")
print("Signing secret recovered securely.")

for attempt in (1, 2):
    signature = sign_payload(secret, body)

    request = urllib.request.Request(
        endpoint.url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "X-PayCore-Event-Id": str(EVENT_ID),
            "X-PayCore-Signature": signature,
        },
        method="POST",
    )

    print(f"\nSending request {attempt}...")

    try:
        with urllib.request.urlopen(request) as response:
            print("HTTP status:", response.status)
            print("Response:", response.read().decode())

    except urllib.error.HTTPError as error:
        print("HTTP error:", error.code)
        print(error.read().decode())
