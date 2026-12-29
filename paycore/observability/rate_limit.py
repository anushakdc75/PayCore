"""Redis atomic fixed-window limiter with explicit fail-open local fallback."""
from __future__ import annotations
import time
from collections import defaultdict, deque
from threading import Lock
try:
    from redis import Redis
    from redis.exceptions import RedisError
except ImportError:
    Redis = None
    class RedisError(Exception):
        pass

_LUA = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return count
"""
class RateLimiter:
    def __init__(self, redis_url: str, limit: int, window_seconds: int = 60, enabled: bool = True):
        self.limit,self.window,self.enabled=limit,window_seconds,enabled
        self.redis=Redis.from_url(redis_url,decode_responses=True,socket_connect_timeout=0.2,socket_timeout=0.2) if enabled and Redis is not None else None
        self.local=defaultdict(deque); self.lock=Lock()
    def allow(self, key: str) -> bool:
        if self.redis is not None:
            try:
                count=int(self.redis.eval(_LUA,1,f"paycore:rate:{key}",self.window))
                return count <= self.limit
            except RedisError:
                # Fail-open is deliberate for availability; monitor Redis errors in production.
                pass
        now=time.monotonic()
        with self.lock:
            bucket=self.local[key]
            while bucket and now-bucket[0]>=self.window: bucket.popleft()
            if len(bucket)>=self.limit: return False
            bucket.append(now)
            return True
    def close(self):
        if self.redis is not None: self.redis.close()
