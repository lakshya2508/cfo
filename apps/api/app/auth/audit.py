"""Minimal structured security audit events without credentials or raw queries."""

import logging
from typing import Literal

from fastapi import Request

logger = logging.getLogger("app.security.audit")


def audit_event(
    request: Request,
    *,
    action: str,
    outcome: Literal["success", "denied", "failed"],
    actor: str | None = None,
    reason: str | None = None,
) -> None:
    event = {
        "event": "security_audit",
        "action": action,
        "outcome": outcome,
        "actor": actor,
        "reason": reason,
        "path": request.url.path,
        "method": request.method,
        "request_id": getattr(request.state, "request_id", None),
    }
    logger.info("security_audit", extra={"event_data": event})
