from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.security import auth
from app.security.context import AppRole


def request(token: str | None = None) -> Request:
    headers = [] if token is None else [(b"authorization", f"Bearer {token}".encode())]
    return Request({"type": "http", "method": "GET", "path": "/api/documents", "headers": headers})


def test_missing_token_returns_401():
    with pytest.raises(HTTPException) as error:
        auth.verify_clerk_request(request())
    assert error.value.status_code == 401


def test_invalid_token_returns_401(monkeypatch):
    client = SimpleNamespace(authenticate_request=lambda *_: (_ for _ in ()).throw(ValueError("invalid")))
    monkeypatch.setattr(auth, "_clerk_client", lambda: client)
    monkeypatch.setenv("CLERK_SECRET_KEY", "test-placeholder")
    with pytest.raises(HTTPException) as error:
        auth.verify_clerk_request(request("bad"))
    assert error.value.status_code == 401


def test_expired_token_returns_401(monkeypatch):
    client = SimpleNamespace(authenticate_request=lambda *_: SimpleNamespace(is_authenticated=False, payload=None))
    monkeypatch.setattr(auth, "_clerk_client", lambda: client)
    monkeypatch.setenv("CLERK_SECRET_KEY", "test-placeholder")
    with pytest.raises(HTTPException) as error:
        auth.verify_clerk_request(request("expired"))
    assert error.value.status_code == 401


def test_wrong_organisation_and_pending_session_are_forbidden(monkeypatch):
    monkeypatch.setenv("CLERK_ALLOWED_ORGANIZATION_ID", "org_a")
    with pytest.raises(HTTPException) as wrong_org:
        auth._context_from_payload({"sub": "user", "org_id": "org_b", "org_role": "org:member"})
    assert wrong_org.value.status_code == 403
    with pytest.raises(HTTPException) as pending:
        auth._context_from_payload({"sub": "user", "org_id": "org_a", "org_role": "org:member", "sts": "pending"})
    assert pending.value.status_code == 403


@pytest.mark.parametrize("clerk_role,role", [("org:admin", AppRole.ADMINISTRATOR), ("org:member", AppRole.MEMBER), ("org:viewer", AppRole.VIEWER)])
def test_verified_roles_are_mapped(monkeypatch, clerk_role, role):
    monkeypatch.setenv("CLERK_ALLOWED_ORGANIZATION_ID", "org_a")
    context = auth._context_from_payload({"sub": "user", "org_id": "org_a", "org_role": clerk_role, "sts": "active"})
    assert context.role is role


@pytest.mark.parametrize("clerk_role,role", [("admin", AppRole.ADMINISTRATOR), ("member", AppRole.MEMBER), ("viewer", AppRole.VIEWER)])
def test_clerk_v2_organisation_claims_are_mapped(monkeypatch, clerk_role, role):
    monkeypatch.setenv("CLERK_ALLOWED_ORGANIZATION_ID", "org_a")
    context = auth._context_from_payload({"sub": "user", "o": {"id": "org_a", "rol": clerk_role, "slg": "blu-i-tech"}, "sts": "active", "v": 2})
    assert context.organization_id == "org_a"
    assert context.role is role


def test_clerk_v2_wrong_organisation_is_forbidden(monkeypatch):
    monkeypatch.setenv("CLERK_ALLOWED_ORGANIZATION_ID", "org_a")
    with pytest.raises(HTTPException) as error:
        auth._context_from_payload({"sub": "user", "o": {"id": "org_b", "rol": "member"}, "sts": "active", "v": 2})
    assert error.value.status_code == 403


def test_unrecognised_role_is_forbidden(monkeypatch):
    monkeypatch.setenv("CLERK_ALLOWED_ORGANIZATION_ID", "org_a")
    with pytest.raises(HTTPException) as error:
        auth._context_from_payload({"sub": "user", "org_id": "org_a", "org_role": "org:owner"})
    assert error.value.status_code == 403


def test_verified_identity_is_synchronised_and_audited(session_factory, monkeypatch):
    from sqlalchemy import select
    from app.database.models import AuditRecord, OrganizationMembership
    from app.security.context import AuthContext

    monkeypatch.setenv("CLERK_ALLOWED_ORGANIZATION_NAME", "Blu I Tech")
    context = AuthContext(user_id="new_user", organization_id="org_new", role=AppRole.MEMBER)
    auth._sync_identity(context)
    with session_factory() as session:
        membership = session.get(OrganizationMembership, ("org_new", "new_user"))
        audit = session.scalar(select(AuditRecord).where(AuditRecord.operation == "membership.synced"))
        assert membership is not None and membership.role == "member" and membership.status == "active"
        assert audit is not None and audit.actor_user_id == "new_user"


def test_verification_options_are_fail_closed(monkeypatch):
    monkeypatch.setenv("CLERK_SECRET_KEY", "test-placeholder")
    monkeypatch.setenv("CLERK_AUTHORIZED_PARTIES", "http://localhost:3000")
    monkeypatch.setenv("CLERK_JWT_AUDIENCE", "bluknowledge")
    options = auth._verification_options()
    assert options.authorized_parties == ["http://localhost:3000"]
    assert options.audience == "bluknowledge"
    assert options.accepts_token == ["session_token"]
