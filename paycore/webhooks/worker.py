"""Webhook worker with resilient polling and an optional Redis lease."""
from __future__ import annotations
import argparse
import logging
import signal
import time
import httpx
try:
    from redis import Redis
    from redis.exceptions import RedisError
except ImportError:
    Redis = None
    class RedisError(Exception):
        pass
from paycore.core.config import get_settings
from paycore.db.session import SessionLocal
from paycore.webhooks.service import deliver_due, publish_outbox

logger = logging.getLogger("paycore.worker")
_stop = False

def run_once() -> dict:
    settings = get_settings()
    lock = None
    redis_client = None
    if settings.redis_worker_lease_enabled:
        redis_client = Redis.from_url(settings.redis_url, socket_connect_timeout=0.3, socket_timeout=0.3)
        try:
            lock = redis_client.lock("paycore:webhook-worker:lease", timeout=300, blocking_timeout=0.1)
            if not lock.acquire(blocking=False):
                redis_client.close()
                return {"skipped": "another worker holds the lease"}
        except RedisError:
            logger.exception("worker_lease_unavailable")
            redis_client.close()
            raise
    try:
        with SessionLocal() as session:
            published = publish_outbox(session)
            session.commit()
            def send(url: str, body: bytes, headers: dict) -> int:
                # Redirects are disabled so signatures are not forwarded to another host.
                with httpx.Client(timeout=10.0, follow_redirects=False) as client:
                    response = client.post(url, content=body, headers=headers)
                    return response.status_code
            counts = deliver_due(session, send)
            session.commit()
            return {"outbox_published": published, **counts}
    finally:
        if lock is not None:
            try:
                lock.release()
            except RedisError:
                logger.exception("worker_lease_release_failed")
        if redis_client is not None:
            redis_client.close()

def run_forever(interval_seconds: float = 2.0) -> None:
    if interval_seconds < 0.25:
        raise ValueError("worker interval must be at least 0.25 seconds")
    global _stop
    _stop = False
    def stop_signal(signum, frame):
        global _stop
        _stop = True
        logger.info("worker_shutdown_requested", extra={"signal": signum})
    signal.signal(signal.SIGTERM, stop_signal)
    signal.signal(signal.SIGINT, stop_signal)
    while not _stop:
        try:
            result = run_once()
            logger.info("worker_poll_complete", extra=result)
        except Exception:
            logger.exception("worker_poll_failed")
        if not _stop:
            time.sleep(interval_seconds)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=float, default=2.0)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    run_once() if args.once else run_forever(args.interval)
