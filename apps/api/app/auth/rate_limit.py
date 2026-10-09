"""Redis-backed fixed-window request limits with fail-closed behavior."""

import hashlib
import json
import logging

from fastapi import HTTPException
from redis.asyncio import Redis

logger = logging.getLogger("app.security.audit")


async def enforce_rate_limit(
    redis: Redis, *, namespace: str, identity: str, limit: int, window_seconds: int = 60
) -> None:
    identity_hash = hashlib.sha256(identity.encode()).hexdigest()
    key = f"rate-limit:v1:{namespace}:{identity_hash}"
    try:
        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, window_seconds)
    except Exception as error:
        raise HTTPException(status_code=503, detail="Rate-limiting service unavailable") from error
    if count > limit:
        logger.warning(
            "%s",
            json.dumps(
                {
                    "event": "security_audit",
                    "action": "rate_limit",
                    "outcome": "denied",
                    "namespace": namespace,
                    "identity_hash": identity_hash,
                    "reason": "quota_exceeded",
                },
                separators=(",", ":"),
            ),
        )
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(window_seconds)},
        )
