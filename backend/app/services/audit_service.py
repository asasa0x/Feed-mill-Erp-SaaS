from __future__ import annotations

from uuid import UUID
from flask import request

from app.extensions import db
from app.models.entities import AuditLog


def record_audit_event(
    *,
    organization_id: UUID,
    actor_user_id: UUID | None,
    action: str,
    resource_type: str,
    resource_id: UUID | None = None,
    branch_id: UUID | None = None,
    details: dict | None = None,
) -> AuditLog:
    ip_address = (
        request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        or request.remote_addr
        or "unknown"
    )[:64]
    user_agent = (request.headers.get("User-Agent") or "")[:300]

    log = AuditLog(
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        branch_id=branch_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        ip_address=ip_address,
        user_agent=user_agent,
        details=details or {},
    )
    db.session.add(log)
    return log

