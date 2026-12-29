from paycore.observability.rate_limit import RateLimiter

def test_local_rate_limit_fallback_enforces_window_limit():
    limiter=RateLimiter("redis://localhost:6379/0",limit=2,window_seconds=60,enabled=False)
    assert limiter.allow("client-a")
    assert limiter.allow("client-a")
    assert not limiter.allow("client-a")
    assert limiter.allow("client-b")
