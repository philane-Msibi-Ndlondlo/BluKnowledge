import os
from functools import lru_cache
from typing import Annotated

from clerk_backend_api import AuthenticateRequestOptions, Clerk
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select

from app.database.connection import SessionLocal
from app.database.models import AppUser, Organization, OrganizationMembership
from app.security.audit import record_audit
from app.security.context import AppRole, AuthContext, CLERK_ROLE_MAP


def _unauthorized(detail: str = "Authentication required") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _forbidden(detail: str = "Organisation access denied") -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


@lru_cache(maxsize=1)
def _clerk_client() -> Clerk:
    return Clerk(bearer_auth=os.getenv("CLERK_SECRET_KEY"))


def _verification_options() -> AuthenticateRequestOptions:
    secret_key = os.getenv("CLERK_SECRET_KEY")
    jwt_key = os.getenv("CLERK_JWT_KEY")
    if not secret_key and not jwt_key:
        raise RuntimeError("CLERK_SECRET_KEY or CLERK_JWT_KEY must be configured")

    authorized_parties = [
        value.strip()
        for value in os.getenv(
            "CLERK_AUTHORIZED_PARTIES",
            "http://localhost:3000,http://127.0.0.1:3000",
        ).split(",")
        if value.strip()
    ]
    audience = os.getenv("CLERK_JWT_AUDIENCE") or None
    return AuthenticateRequestOptions(
        secret_key=secret_key,
        jwt_key=jwt_key,
        audience=audience,
        authorized_parties=authorized_parties,
        accepts_token=["session_token"],
        clock_skew_in_ms=5_000,
    )


def verify_clerk_request(request: Request) -> dict:
    authorization = request.headers.get("authorization", "")
    if not authorization.startswith("Bearer "):
        raise _unauthorized()

    try:
        state = _clerk_client().authenticate_request(request, _verification_options())
    except Exception as exc:
        raise _unauthorized("Invalid authentication token") from exc

    if not state.is_authenticated or not state.payload:
        raise _unauthorized("Invalid or expired authentication token")
    return state.payload


def _context_from_payload(payload: dict) -> AuthContext:
    user_id = payload.get("sub")
    organization_id = payload.get("org_id")
    clerk_role = payload.get("org_role")
    compact_organization = payload.get("o")
    if isinstance(compact_organization, dict):
        organization_id = compact_organization.get("id") or organization_id
        compact_role = compact_organization.get("rol")
        if compact_role:
            clerk_role = compact_role if compact_role.startswith("org:") else f"org:{compact_role}"
    session_status = payload.get("sts")

    if session_status and session_status != "active":
        raise _forbidden("Complete organisation onboarding before continuing")
    if not user_id:
        raise _unauthorized("Authentication token has no user identity")
    if not organization_id:
        raise _forbidden("An active organisation is required")

    allowed_organization_id = os.getenv("CLERK_ALLOWED_ORGANIZATION_ID")
    if not allowed_organization_id:
        raise _forbidden("The authorised organisation is not configured")
    if organization_id != allowed_organization_id:
        raise _forbidden()

    role = CLERK_ROLE_MAP.get(clerk_role)
    if role is None:
        raise _forbidden("Organisation role is not authorised")

    return AuthContext(
        user_id=user_id,
        organization_id=organization_id,
        role=role,
        session_id=payload.get("sid"),
    )


def _sync_identity(context: AuthContext) -> None:
    organization_name = os.getenv("CLERK_ALLOWED_ORGANIZATION_NAME", "Blu I Tech")
    with SessionLocal.begin() as session:
        organization = session.get(Organization, context.organization_id)
        if organization is None:
            session.add(Organization(id=context.organization_id, name=organization_name))
        elif organization.name != organization_name:
            organization.name = organization_name

        if session.get(AppUser, context.user_id) is None:
            session.add(AppUser(id=context.user_id))
        session.flush()

        membership = session.execute(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == context.organization_id,
                OrganizationMembership.user_id == context.user_id,
            )
        ).scalar_one_or_none()
        membership_changed = membership is None or membership.role != context.role.value or membership.status != "active"
        if membership is None:
            membership = OrganizationMembership(
                organization_id=context.organization_id,
                user_id=context.user_id,
                role=context.role.value,
                status="active",
            )
            session.add(membership)
        else:
            membership.role = context.role.value
            membership.status = "active"
        if membership_changed:
            session.flush()
            record_audit(
                session,
                context,
                "membership.synced",
                "membership",
                f"{context.organization_id}:{context.user_id}",
                {"role": context.role.value, "status": "active"},
            )


def require_auth(request: Request) -> AuthContext:
    context = _context_from_payload(verify_clerk_request(request))
    _sync_identity(context)
    return context


AuthDependency = Annotated[AuthContext, Depends(require_auth)]


def require_roles(*roles: AppRole):
    def dependency(context: AuthDependency) -> AuthContext:
        if context.role not in set(roles):
            raise _forbidden("Your role does not permit this operation")
        return context

    return dependency
