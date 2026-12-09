from __future__ import annotations

import os
from functools import lru_cache

from fastapi import HTTPException, status
from redis import Redis
from redis.exceptions import RedisError

from app.security.context import AuthContext


@lru_cache(maxsize=1)
def _redis() -> Redis:
    return Redis.from_url(
        os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"),
        socket_connect_timeout=1,
        socket_timeout=1,
        decode_responses=True,
    )


def enforce_rate_limit(context: AuthContext, scope: str, limit: int) -> None:
    if os.getenv("RATE_LIMIT_ENABLED", "false").lower() != "true":
        return
    key = f"bluknowledge:rate:{context.organization_id}:{context.user_id}:{scope}"
    try:
        with _redis().pipeline(transaction=True) as pipeline:
            pipeline.incr(key)
            pipeline.expire(key, 60, nx=True)
            count, _ = pipeline.execute()
    except RedisError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Request controls are temporarily unavailable",
        ) from exc
    if int(count) > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Request rate limit exceeded",
            headers={"Retry-After": "60"},
        )

