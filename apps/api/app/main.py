"""FastAPI application entry point."""

import hmac
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.responses import Response as FastAPIResponse
from pydantic import BaseModel, Field, SecretStr
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.analytics.service import calculate_technical_analytics
from app.auth.audit import audit_event
from app.auth.dependencies import require_analysis_user, require_authenticated_user
from app.auth.rate_limit import enforce_rate_limit
from app.auth.security import AuthService, Principal
from app.config import get_settings
from app.evidence.builders import build_market_evidence
from app.logging_config import configure_logging
from app.market_data.nse_stockwise_provider import MarketDataUnavailable
from app.market_data.provider import MarketDataProvider, create_provider
from app.observability import HTTP_LATENCY, HTTP_REQUESTS, metrics_response
from app.orchestration.schemas import QueryRequest, QueryResponse
from app.orchestration.service import QueryOrchestrator
from app.schemas import (
    ComponentHealth,
    EvidenceCollection,
    Instrument,
    LiveHealthResponse,
    MarketStatusResponse,
    OHLCVResponse,
    PriceResponse,
    ReadinessResponse,
    TechnicalAnalyticsResponse,
)
from app.tracing import configure_tracing, tracer

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    configure_tracing(settings.app_name, settings.otel_exporter_otlp_endpoint)
    app.state.db_engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    app.state.redis = Redis.from_url(settings.redis_url, decode_responses=True)
    app.state.auth_service = AuthService(settings)
    app.state.market_data_provider = create_provider(settings)
    app.state.query_orchestrator = QueryOrchestrator(app.state.market_data_provider)
    provider_start = getattr(app.state.market_data_provider, "start", None)
    if callable(provider_start):
        await provider_start()
    logger.info("service_started", extra={"environment": settings.app_env})
    try:
        yield
    finally:
        provider_close = getattr(app.state.market_data_provider, "close", None)
        if callable(provider_close):
            await provider_close()
        await app.state.redis.aclose()
        await app.state.db_engine.dispose()
        logger.info("service_stopped")


app = FastAPI(title=get_settings().app_name, version="0.1.0", lifespan=lifespan)


@app.exception_handler(MarketDataUnavailable)
async def market_data_unavailable_handler(
    request: Request, error: MarketDataUnavailable
) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(error)})


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: SecretStr = Field(min_length=12, max_length=200)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: int
    scopes: list[str]


class AuthenticatedUserResponse(BaseModel):
    user_id: str
    scopes: list[str]
    expires_at: int


@app.post("/auth/token", response_model=TokenResponse, tags=["authentication"])
async def create_access_token(payload: LoginRequest, request: Request) -> TokenResponse:
    """Exchange configured credentials for a short-lived scoped access token."""
    service: AuthService = request.app.state.auth_service
    if not service.configured:
        raise HTTPException(status_code=503, detail="Authentication is not configured")
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    await enforce_rate_limit(
        request.app.state.redis,
        namespace="login",
        identity=client_ip,
        limit=settings.auth_login_rate_limit,
    )
    await enforce_rate_limit(
        request.app.state.redis,
        namespace="login-user",
        identity=payload.username.casefold(),
        limit=settings.auth_login_rate_limit,
    )
    user = service.authenticate(payload.username, payload.password)
    if user is None:
        audit_event(request, action="auth.login", outcome="denied", reason="invalid_credentials")
        raise HTTPException(
            status_code=401,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token, expires_at = service.create_token(user)
    audit_event(request, action="auth.login", outcome="success", actor=user.username)
    return TokenResponse(access_token=token, expires_at=expires_at, scopes=user.scopes)


@app.get("/auth/me", response_model=AuthenticatedUserResponse, tags=["authentication"])
async def get_authenticated_user(
    principal: Annotated[Principal, Depends(require_authenticated_user)],
) -> AuthenticatedUserResponse:
    return AuthenticatedUserResponse(
        user_id=principal.user_id,
        scopes=sorted(principal.scopes),
        expires_at=principal.expires_at,
    )


@app.post("/auth/logout", status_code=204, tags=["authentication"])
async def revoke_access_token(
    request: Request,
    principal: Annotated[Principal, Depends(require_authenticated_user)],
) -> Response:
    remaining = max(1, principal.expires_at - int(datetime.now(UTC).timestamp()))
    try:
        await request.app.state.redis.set(
            f"auth:revoked:v1:{principal.token_id}", "1", ex=remaining
        )
    except Exception as error:
        raise HTTPException(status_code=503, detail="Authentication service unavailable") from error
    audit_event(request, action="auth.logout", outcome="success", actor=principal.user_id)
    return Response(status_code=204)


@app.get("/health/live", response_model=LiveHealthResponse, tags=["health"])
async def liveness() -> LiveHealthResponse:
    """Report that the API process is running."""
    return LiveHealthResponse(status="ok")


@app.get(
    "/health/ready",
    response_model=ReadinessResponse,
    tags=["health"],
    responses={503: {"model": ReadinessResponse}},
)
async def readiness(request: Request, response: Response) -> ReadinessResponse:
    """Check database and cache connectivity without exposing credentials."""
    engine: AsyncEngine = request.app.state.db_engine
    redis: Redis = request.app.state.redis
    components: dict[str, ComponentHealth] = {}

    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        components["postgres"] = ComponentHealth(status="ok")
    except Exception:
        logger.exception("readiness_check_failed", extra={"component": "postgres"})
        components["postgres"] = ComponentHealth(status="error", detail="unavailable")

    try:
        await redis.ping()
        components["redis"] = ComponentHealth(status="ok")
    except Exception:
        logger.exception("readiness_check_failed", extra={"component": "redis"})
        components["redis"] = ComponentHealth(status="error", detail="unavailable")

    ready = all(component.status == "ok" for component in components.values())
    if not ready:
        response.status_code = 503
    return ReadinessResponse(status="ok" if ready else "error", components=components)


def _market_data_provider(request: Request) -> MarketDataProvider:
    return request.app.state.market_data_provider


@app.post("/analysis/query", response_model=QueryResponse, tags=["analysis"])
async def analyze_query(
    payload: QueryRequest,
    request: Request,
    principal: Annotated[Principal, Depends(require_analysis_user)],
) -> QueryResponse:
    """Run a bounded financial query and return results with an auditable trace."""
    orchestrator = getattr(request.app.state, "query_orchestrator", None)
    if orchestrator is None:
        orchestrator = QueryOrchestrator(_market_data_provider(request))
    with tracer.start_as_current_span("analysis.query") as span:
        result = await orchestrator.execute(
            payload, user_id=principal.user_id, request_id=request.state.request_id
        )
        span.set_attribute("analysis.intent", result.intent)
        span.set_attribute("analysis.status", result.status)
        span.set_attribute("analysis.tools_count", len(result.trace.tools_called))
        span.set_attribute("analysis.error_count", len(result.trace.errors))
    audit_event(
        request,
        action="analysis.query",
        outcome="success",
        actor=principal.user_id,
        reason=result.status,
    )
    return result


@app.get("/metrics", include_in_schema=False)
async def prometheus_metrics(request: Request) -> FastAPIResponse:
    """Expose aggregate metrics; non-development deployments require a bearer token."""
    settings = get_settings()
    expected = settings.metrics_bearer_token.get_secret_value()
    supplied = request.headers.get("authorization", "")
    if settings.app_env != "development" and (
        not expected or not hmac.compare_digest(supplied, f"Bearer {expected}")
    ):
        raise HTTPException(status_code=404, detail="Not found")
    body, content_type = metrics_response()
    return FastAPIResponse(content=body, media_type=content_type)


@app.get("/market/symbols/{query}", response_model=Instrument, tags=["market data"])
async def resolve_symbol(query: str, request: Request) -> Instrument:
    """Resolve a supported symbol or company name, defaulting bare symbols to NSE."""
    instrument = _market_data_provider(request).resolve_symbol(query)
    if instrument is None:
        raise HTTPException(status_code=404, detail="Unknown or unsupported symbol")
    return instrument


@app.get("/market/{symbol}/price", response_model=PriceResponse, tags=["market data"])
async def get_price(symbol: str, request: Request) -> PriceResponse:
    """Return a clearly simulated price observation from the configured provider."""
    provider = _market_data_provider(request)
    instrument = provider.resolve_symbol(symbol)
    if instrument is None:
        raise HTTPException(status_code=404, detail="Unknown or unsupported symbol")
    return await provider.get_price(instrument)


@app.get("/market/{symbol}/ohlcv", response_model=OHLCVResponse, tags=["market data"])
async def get_ohlcv(
    symbol: str,
    request: Request,
    limit: int = Query(default=30, ge=1, le=250),
) -> OHLCVResponse:
    """Return daily synthetic candles for development and UI integration."""
    provider = _market_data_provider(request)
    instrument = provider.resolve_symbol(symbol)
    if instrument is None:
        raise HTTPException(status_code=404, detail="Unknown or unsupported symbol")
    return await provider.get_ohlcv(instrument, limit)


@app.get(
    "/market/{symbol}/analytics",
    response_model=TechnicalAnalyticsResponse,
    tags=["analytics"],
)
async def get_technical_analytics(
    symbol: str,
    request: Request,
    limit: int = Query(default=250, ge=1, le=250),
) -> TechnicalAnalyticsResponse:
    """Calculate deterministic indicators from provider OHLCV; unavailable windows are null."""
    provider = _market_data_provider(request)
    instrument = provider.resolve_symbol(symbol)
    if instrument is None:
        raise HTTPException(status_code=404, detail="Unknown or unsupported symbol")
    ohlcv = await provider.get_ohlcv(instrument, limit)
    try:
        return calculate_technical_analytics(instrument, ohlcv.candles, ohlcv.provenance)
    except ValueError as error:
        logger.exception("analytics_input_invalid", extra={"symbol": instrument.symbol})
        raise HTTPException(
            status_code=502, detail="Provider returned invalid OHLCV data"
        ) from error


@app.get(
    "/market/{symbol}/evidence",
    response_model=EvidenceCollection,
    tags=["evidence"],
)
async def get_market_evidence(
    symbol: str,
    request: Request,
    limit: int = Query(default=250, ge=1, le=250),
) -> EvidenceCollection:
    """Collect, validate, and rank price plus deterministic indicator evidence."""
    provider = _market_data_provider(request)
    instrument = provider.resolve_symbol(symbol)
    if instrument is None:
        raise HTTPException(status_code=404, detail="Unknown or unsupported symbol")
    price = await provider.get_price(instrument)
    ohlcv = await provider.get_ohlcv(instrument, limit)
    try:
        analytics = calculate_technical_analytics(instrument, ohlcv.candles, ohlcv.provenance)
    except ValueError as error:
        logger.exception("evidence_input_invalid", extra={"symbol": instrument.symbol})
        raise HTTPException(
            status_code=502, detail="Provider returned invalid OHLCV data"
        ) from error
    return build_market_evidence(price, analytics)


@app.get("/market/status/{exchange}", response_model=MarketStatusResponse, tags=["market data"])
async def get_market_status(
    exchange: Literal["NSE", "BSE"], request: Request
) -> MarketStatusResponse:
    """Return the mock weekday session window; exchange holidays are not modeled."""
    observed_at = datetime.now(UTC)
    return await _market_data_provider(request).get_market_status(exchange, observed_at)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Return a generic error and log only non-sensitive exception metadata."""
    logger.error(
        "unhandled_request_error",
        extra={"path": request.url.path, "exception_type": type(exc).__name__},
    )
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@app.middleware("http")
async def security_headers(request: Request, call_next):
    request.state.request_id = str(uuid4())
    started = time.perf_counter()
    with tracer.start_as_current_span("http.request") as span:
        response = await call_next(request)
        route = getattr(request.scope.get("route"), "path", "unmatched")
        span.set_attribute("http.request.method", request.method)
        span.set_attribute("http.route", route)
        span.set_attribute("http.response.status_code", response.status_code)
        span.set_attribute("request.id", request.state.request_id)
    route = getattr(request.scope.get("route"), "path", "unmatched")
    elapsed = time.perf_counter() - started
    HTTP_REQUESTS.labels(request.method, route, str(response.status_code)).inc()
    HTTP_LATENCY.labels(request.method, route).observe(elapsed)
    logger.info(
        "http_request_complete",
        extra={
            "request_id": request.state.request_id,
            "method": request.method,
            "route": route,
            "status_code": response.status_code,
            "latency_ms": round(elapsed * 1000, 2),
        },
    )
    response.headers.setdefault("X-Request-ID", request.state.request_id)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.url.path.startswith(("/auth/", "/analysis/")):
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("Pragma", "no-cache")
    return response
