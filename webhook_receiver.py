
import json
import os
import time
import hmac
import sqlite3

from http.server import BaseHTTPRequestHandler, HTTPServer

from paycore.webhooks.signing import sign_payload


WEBHOOK_SECRET = os.environ.get("PAYCORE_WEBHOOK_SECRET", "").encode()

DB_PATH = "webhook_receiver.db"


def initialize_database():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS processed_events (
                event_id TEXT PRIMARY KEY,
                event_type TEXT NOT NULL,
                processed_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()


def process_event_once(event_id, event_type):
    """
    Atomically record an event ID.
    Returns True for a new event and False for a duplicate.
    """
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.execute(
            """
            INSERT OR IGNORE INTO processed_events
            (event_id, event_type)
            VALUES (?, ?)
            """,
            (event_id, event_type),
        )
        conn.commit()
        return cursor.rowcount == 1


class WebhookReceiver(BaseHTTPRequestHandler):

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)

        signature = self.headers.get("X-PayCore-Signature", "")
        event_id = self.headers.get("X-PayCore-Event-Id", "")

        if not WEBHOOK_SECRET:
            self.send_error(500, "Webhook secret not configured")
            return

        # Verify timestamp and HMAC.
        try:
            fields = dict(
                part.split("=", 1)
                for part in signature.split(",")
            )

            timestamp = int(fields["t"])
            supplied = fields["v1"]

        except (ValueError, KeyError):
            self.send_error(401, "Malformed signature")
            return

        timestamp_age = abs(int(time.time()) - timestamp)

        expected = sign_payload(
            WEBHOOK_SECRET,
            body,
            timestamp,
        ).split("v1=", 1)[1]

        timestamp_valid = timestamp_age <= 300
        hmac_valid = hmac.compare_digest(expected, supplied)

        if not timestamp_valid or not hmac_valid:
            print("REJECTED: Invalid signature")
            print("Timestamp valid:", timestamp_valid)
            print("HMAC valid:", hmac_valid)
            self.send_error(401, "Invalid webhook signature")
            return

        # Parse event.
        try:
            payload = json.loads(body)
        except json.JSONDecodeError:
            self.send_error(400, "Invalid JSON")
            return

        if not event_id:
            self.send_error(400, "Missing event ID")
            return

        event_type = payload.get("type")

        if not event_type:
            self.send_error(400, "Missing event type")
            return

        # Idempotency check.
        try:
            is_new = process_event_once(event_id, event_type)
        except sqlite3.Error:
            self.send_error(500, "Could not record event")
            return

        if not is_new:
            print("DUPLICATE EVENT:", event_id)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Already processed")
            return

        # First successful receipt.
        print("\n========== VERIFIED WEBHOOK ==========")
        print("Event ID:", event_id)
        print("Event:", event_type)
        print("Payload:", payload)
        print("Signature: VALID")
        print("Processing: FIRST DELIVERY")
        print("======================================\n")

        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")


if __name__ == "__main__":
    initialize_database()

    server = HTTPServer(("127.0.0.1", 9000), WebhookReceiver)

    print("Idempotent webhook receiver running on port 9000")
    print("Database:", DB_PATH)

    server.serve_forever()
