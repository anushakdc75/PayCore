
from paycore.observability import rate_limit


def test_local_rate_limit_fallback_enforces_window_limit():
    limiter = rate_limit.RateLimiter(
        "redis://localhost:6379/0",
        limit=2,
        window_seconds=60,
        enabled=False,
    )

    assert limiter.allow("client-a")
    assert limiter.allow("client-a")
    assert not limiter.allow("client-a")
    assert limiter.allow("client-b")


def test_redis_rate_limit_enforces_shared_limit(monkeypatch):
    class FakeRedis:
        def __init__(self):
            self.counts = {}

        def eval(self, script, numkeys, key, window):
            self.counts[key] = self.counts.get(key, 0) + 1
            return self.counts[key]

        def close(self):
            pass

    fake = FakeRedis()
    monkeypatch.setattr(
        rate_limit,
        "Redis",
        type("FakeRedisFactory", (), {
            "from_url": staticmethod(lambda *args, **kwargs: fake)
        }),
    )

    limiter = rate_limit.RateLimiter(
        "redis://localhost:6379/0", limit=2, enabled=True
    )

    assert limiter.allow("client-a")
    assert limiter.allow("client-a")
    assert not limiter.allow("client-a")
    assert limiter.allow("client-b")


def test_redis_failure_uses_local_fallback(monkeypatch):
    class FakeRedis:
        def eval(self, *args, **kwargs):
            raise rate_limit.RedisError("Redis unavailable")

        def close(self):
            pass

    monkeypatch.setattr(
        rate_limit,
        "Redis",
        type("FakeRedisFactory", (), {
            "from_url": staticmethod(lambda *args, **kwargs: FakeRedis())
        }),
    )

    limiter = rate_limit.RateLimiter(
        "redis://localhost:6379/0", limit=2, enabled=True
    )

    assert limiter.allow("client-a")
    assert limiter.allow("client-a")
    assert not limiter.allow("client-a")


def test_close_closes_redis_connection(monkeypatch):
    class FakeRedis:
        closed = False

        def close(self):
            self.closed = True

    fake = FakeRedis()

    monkeypatch.setattr(
        rate_limit,
        "Redis",
        type("FakeRedisFactory", (), {
            "from_url": staticmethod(lambda *args, **kwargs: fake)
        }),
    )

    limiter = rate_limit.RateLimiter(
        "redis://localhost:6379/0", limit=2, enabled=True
    )

    limiter.close()
    assert fake.closed
