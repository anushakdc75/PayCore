"""Timestamped HMAC-SHA256 webhook signatures."""
from __future__ import annotations
import hashlib
import hmac
import time

def sign_payload(secret: bytes, body: bytes, timestamp: int | None = None) -> str:
    timestamp = int(time.time()) if timestamp is None else int(timestamp)
    digest = hmac.new(secret, str(timestamp).encode() + b"." + body, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"

def verify_signature(secret: bytes, body: bytes, signature: str, *, tolerance_seconds: int = 300,
                     now: int | None = None) -> bool:
    try:
        fields = dict(part.split("=", 1) for part in signature.split(","))
        timestamp, supplied = int(fields["t"]), fields["v1"]
    except (ValueError, KeyError):
        return False
    current = int(time.time()) if now is None else int(now)
    if abs(current - timestamp) > tolerance_seconds:
        return False
    expected = sign_payload(secret, body, timestamp).split("v1=", 1)[1]
    return hmac.compare_digest(expected, supplied)
