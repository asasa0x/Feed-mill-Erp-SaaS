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
    """Apply PostgreSQL RLS role & session variables on the active transaction."""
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
        connection.execute(text("SET LOCAL app.system_bootstrap = 'true'"))
        connection.execute(text("SET LOCAL app.is_platform_super_admin = 'false'"))
        connection.execute(text("SET LOCAL app.current_organization_id = ''"))
        connection.execute(text("SET LOCAL app.current_user_id = ''"))
        connection.execute(text("SET LOCAL app.current_district_id = ''"))
        connection.execute(text("SET LOCAL app.current_scope_level = 'organization'"))
        return

    connection.execute(text("SET LOCAL app.system_bootstrap = 'false'"))
    if ctx is not None:
        connection.execute(
            text("SELECT set_config('app.is_platform_super_admin', :is_sa, true)"),
            {"is_sa": "true" if ctx.is_platform_super_admin else "false"},
        )
        connection.execute(
            text("SELECT set_config('app.current_organization_id', :org_id, true)"),
            {"org_id": str(ctx.organization_id)},
        )
        connection.execute(
            text("SELECT set_config('app.current_user_id', :user_id, true)"),
            {"user_id": str(ctx.user_id)},
        )
        connection.execute(
            text("SELECT set_config('app.current_scope_level', :scope, true)"),
            {"scope": ctx.scope_level},
        )
        connection.execute(
            text("SELECT set_config('app.current_district_id', :dist_id, true)"),
            {"dist_id": str(ctx.district_id) if ctx.district_id else ""},
        )
    else:
        # Fail-closed when unauthenticated
        connection.execute(text("SET LOCAL app.is_platform_super_admin = 'false'"))
        connection.execute(text("SET LOCAL app.current_organization_id = ''"))
        connection.execute(text("SET LOCAL app.current_user_id = ''"))
        connection.execute(text("SET LOCAL app.current_district_id = ''"))
        connection.execute(text("SET LOCAL app.current_scope_level = 'branch'"))


_RLS_HOOK_REGISTERED = False


def register_rls_session_hooks(db_session) -> None:
    global _RLS_HOOK_REGISTERED
    if _RLS_HOOK_REGISTERED:
        return

    @event.listens_for(db_session, "after_begin")
    def _after_begin(session, transaction, connection):
        apply_rls_to_connection(connection)

    _RLS_HOOK_REGISTERED = True


def activate_system_bootstrap(db_session) -> None:
    g.rls_bootstrap = True
    g.rls_context = None
    conn = db_session.connection()
    apply_rls_to_connection(conn)


def activate_tenant_rls(db_session, ctx: RLSContext) -> None:
    g.rls_bootstrap = False
    g.rls_context = ctx
    conn = db_session.connection()
    apply_rls_to_connection(conn)
