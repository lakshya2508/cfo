"""FastAPI bearer-token and scope dependencies."""

from typing import Annotated

from fastapi import Header, HTTPException, Request
from redis.asyncio import Redis

from app.auth.audit import audit_event
from app.auth.rate_limit import enforce_rate_limit
from app.auth.security import AuthenticationError, Principal
from app.config import get_settings


async def require_analysis_user(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> Principal:
    service = request.app.state.auth_service
    if not service.configured:
        raise HTTPException(status_code=503, detail="Analysis authentication is not configured")
    if not authorization or not authorization.startswith("Bearer "):
        audit_event(request, action="analysis.query", outcome="denied", reason="missing_token")
        raise HTTPException(
            status_code=401,
            detail="A bearer token is required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = authorization[7:].strip()
    try:
        principal = service.verify_token(token)
    except AuthenticationError as error:
        audit_event(request, action="analysis.query", outcome="denied", reason="invalid_token")
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error
    redis: Redis = request.app.state.redis
    try:
        revoked = await redis.exists(f"auth:revoked:v1:{principal.token_id}")
    except Exception as error:
        raise HTTPException(status_code=503, detail="Authentication service unavailable") from error
    if revoked:
        audit_event(request, action="analysis.query", outcome="denied", reason="revoked_token")
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if "analysis:query" not in principal.scopes:
        audit_event(
            request,
            action="analysis.query",
            outcome="denied",
            actor=principal.user_id,
            reason="insufficient_scope",
        )
        raise HTTPException(status_code=403, detail="Required scope: analysis:query")
    settings = get_settings()
    await enforce_rate_limit(
        redis,
        namespace="analysis",
        identity=principal.user_id,
        limit=settings.auth_query_rate_limit,
    )
    return principal


async def require_authenticated_user(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> Principal:
    """Validate a bearer token without requiring the analysis permission."""
    service = request.app.state.auth_service
    if not service.configured:
        raise HTTPException(status_code=503, detail="Authentication is not configured")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            401, "A bearer token is required", headers={"WWW-Authenticate": "Bearer"}
        )
    try:
        principal = service.verify_token(authorization[7:].strip())
    except AuthenticationError as error:
        raise HTTPException(
            401, "Invalid or expired bearer token", headers={"WWW-Authenticate": "Bearer"}
        ) from error
    redis: Redis = request.app.state.redis
    try:
        revoked = await redis.exists(f"auth:revoked:v1:{principal.token_id}")
    except Exception as error:
        raise HTTPException(status_code=503, detail="Authentication service unavailable") from error
    if revoked:
        raise HTTPException(
            401, "Invalid or expired bearer token", headers={"WWW-Authenticate": "Bearer"}
        )
    return principal
