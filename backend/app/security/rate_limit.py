from __future__ import annotations

from collections import defaultdict, deque
from functools import wraps
import logging
import threading
import time
from typing import Any, Callable
import uuid

from flask import current_app, jsonify, request

try:
    import redis as redis_lib
except ImportError:  # pragma: no cover
    redis_lib = None

logger = logging.getLogger(__name__)


class SlidingWindowRateLimiter:
    """Distributed Redis-backed sliding-window rate limiter with safe in-memory dev fallback.

    When REDIS_URL is configured (or a Redis/FakeRedis client is attached), rate limits
    are enforced atomically across all Gunicorn workers via Redis sorted sets.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._redis_client: Any = None
        self._redis_url_bound: str | None = None

    def set_redis_client(self, client: Any | None) -> None:
        """Explicitly attach a Redis/FakeRedis client (used for production pools & tests)."""
        with self._lock:
            self._redis_client = client
            self._redis_url_bound = "__injected__" if client is not None else None

    def _get_redis_client(self) -> Any | None:
        if self._redis_client is not None:
            return self._redis_client
        url = ""
        try:
            url = str(current_app.config.get("REDIS_URL", "") or "").strip()
        except RuntimeError:
            url = ""
        if not url or redis_lib is None:
            return None
        with self._lock:
            if self._redis_client is None or self._redis_url_bound != url:
                self._redis_client = redis_lib.from_url(
                    url,
                    decode_responses=True,
                    socket_connect_timeout=1.5,
                    socket_timeout=1.5,
                )
                self._redis_url_bound = url
        return self._redis_client

    @property
    def backend_mode(self) -> str:
        return "redis" if self._get_redis_client() is not None else "in_memory"

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
            client = self._redis_client
        if client is not None:
            try:
                for k in client.scan_iter("fm_erp:rl:*"):
                    client.delete(k)
            except Exception as exc:  # pragma: no cover
                logger.warning("Redis rate limiter reset error: %s", exc)

    def _check_redis(self, client: Any, key: str, max_requests: int, window_seconds: int) -> tuple[bool, int]:
        rkey = f"fm_erp:rl:{key}"
        now = time.time()
        cutoff = now - window_seconds
        member = f"{now}:{uuid.uuid4().hex[:8]}"

        pipe = client.pipeline(transaction=True)
        pipe.zremrangebyscore(rkey, 0, cutoff)
        pipe.zcard(rkey)
        _, current_count = pipe.execute()

        if int(current_count) >= max_requests:
            oldest = client.zrange(rkey, 0, 0, withscores=True)
            retry_after = max(1, int(window_seconds - (now - float(oldest[0][1])))) if oldest else window_seconds
            return False, retry_after

        pipe2 = client.pipeline(transaction=True)
        pipe2.zadd(rkey, {member: now})
        pipe2.expire(rkey, window_seconds + 5)
        pipe2.execute()
        return True, 0

    def _check_memory(self, key: str, max_requests: int, window_seconds: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= max_requests:
                retry_after = max(1, int(window_seconds - (now - bucket[0])))
                return False, retry_after
            bucket.append(now)
            return True, 0

    def check(self, key: str, max_requests: int, window_seconds: int) -> tuple[bool, int]:
        client = self._get_redis_client()
        if client is not None:
            try:
                return self._check_redis(client, key, max_requests, window_seconds)
            except Exception as exc:
                logger.warning("Redis rate limiter unavailable (%s); applying configured fallback.", exc)
                fail_open = True
                try:
                    fail_open = bool(current_app.config.get("RATE_LIMIT_FAIL_OPEN", True))
                except RuntimeError:
                    pass
                if not fail_open:
                    return False, window_seconds
        return self._check_memory(key, max_requests, window_seconds)


rate_limiter = SlidingWindowRateLimiter()


def _client_ip() -> str:
    return (
        request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        or request.remote_addr
        or "unknown"
    )


def check_general_api_rate_limit():
    """Applies general API rate limiting separately from stricter auth endpoint limits."""
    if not request.path.startswith("/api/") or request.path == "/api/v1/health":
        return None
    if request.path.startswith("/api/v1/auth/"):
        return None  # Auth routes use stricter limit_auth_requests
    max_req = int(current_app.config.get("RATE_LIMIT_API_MAX_REQUESTS", 300))
    window = int(current_app.config.get("RATE_LIMIT_API_WINDOW_SECONDS", 60))
    if max_req <= 0:
        return None
    allowed, retry_after = rate_limiter.check(f"api:{_client_ip()}", max_req, window)
    if not allowed:
        resp = jsonify(
            {
                "error": {
                    "code": "API_RATE_LIMITED",
                    "message": "Too many API requests. Please slow down and retry later.",
                }
            }
        )
        resp.status_code = 429
        resp.headers["Retry-After"] = str(retry_after)
        return resp
    return None


def limit_auth_requests(scope: str) -> Callable:
    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            max_req = int(current_app.config.get("RATE_LIMIT_AUTH_MAX_REQUESTS", 15))
            window = int(current_app.config.get("RATE_LIMIT_AUTH_WINDOW_SECONDS", 60))
            key = f"auth:{scope}:{_client_ip()}"
            allowed, retry_after = rate_limiter.check(key, max_req, window)
            if not allowed:
                resp = jsonify(
                    {
                        "error": {
                            "code": "RATE_LIMITED",
                            "message": "Too many authentication requests. Please retry later.",
                        }
                    }
                )
                resp.status_code = 429
                resp.headers["Retry-After"] = str(retry_after)
                return resp
            return fn(*args, **kwargs)

        return wrapper

    return decorator
