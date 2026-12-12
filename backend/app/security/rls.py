from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from flask import current_app, g, has_app_context, has_request_context
from sqlalchemy import event, text


@dataclass(frozen=True)
class RLSContext:
    organization_id: UUID
    user_id: UUID
    scope_level: str  # 'organization' | 'district' | 'branch'
    district_id: UUID | None = None
    is_platform_super_admin: bool = False


def apply_rls_to_connection(connection) -> None:
    """Apply PostgreSQL RLS role & session variables on the active transaction in minimal round-trips."""
    if not has_app_context() or not has_request_context():
        return

    role_name = current_app.config.get("DB_ENFORCE_RLS_ROLE", "erp_app_user")
    bootstrap = bool(getattr(g, "rls_bootstrap", False))
    ctx: RLSContext | None = getattr(g, "rls_context", None)

    if role_name:
        # Role name is strictly validated identifier from app config
        safe_role = "".join(ch for ch in role_name if ch.isalnum() or ch == "_")
        if safe_role:
            connection.execute(text(f"SET LOCAL ROLE {safe_role}"))

    if bootstrap:
        params = {
            "bs": "true",
            "sa": "false",
            "org": "",
            "uid": "",
            "scope": "organization",
            "dist": "",
        }
    elif ctx is not None:
        params = {
            "bs": "false",
            "sa": "true" if ctx.is_platform_super_admin else "false",
            "org": str(ctx.organization_id),
            "uid": str(ctx.user_id),
            "scope": ctx.scope_level,
            "dist": str(ctx.district_id) if ctx.district_id else "",
        }
    else:
        # Fail-closed when unauthenticated
        params = {
            "bs": "false",
            "sa": "false",
            "org": "",
            "uid": "",
            "scope": "branch",
            "dist": "",
        }

    connection.execute(
        text(
            "SELECT "
            "set_config('app.system_bootstrap', :bs, true), "
            "set_config('app.is_platform_super_admin', :sa, true), "
            "set_config('app.current_organization_id', :org, true), "
            "set_config('app.current_user_id', :uid, true), "
            "set_config('app.current_scope_level', :scope, true), "
            "set_config('app.current_district_id', :dist, true)"
        ),
        params,
    )


_RLS_HOOK_REGISTERED = False


def register_rls_session_hooks(db_session) -> None:
    global _RLS_HOOK_REGISTERED
    if _RLS_HOOK_REGISTERED:
        return

    @event.listens_for(db_session, "after_begin")
    def _after_begin(session, transaction, connection):
        apply_rls_to_connection(connection)

    _RLS_HOOK_REGISTERED = True


def _session_in_transaction(db_session) -> bool:
    sess = db_session() if callable(db_session) else db_session
    return bool(sess.in_transaction())


def activate_system_bootstrap(db_session) -> None:
    g.rls_bootstrap = True
    g.rls_context = None
    was_in_tx = _session_in_transaction(db_session)
    conn = db_session.connection()
    # When starting a new transaction, after_begin already applied the updated RLS settings once.
    if was_in_tx:
        apply_rls_to_connection(conn)


def activate_tenant_rls(db_session, ctx: RLSContext) -> None:
    g.rls_bootstrap = False
    g.rls_context = ctx
    was_in_tx = _session_in_transaction(db_session)
    conn = db_session.connection()
    if was_in_tx:
        apply_rls_to_connection(conn)
