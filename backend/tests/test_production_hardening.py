from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.runtime import ProductionConfigurationError, validate_production_environment
from app.security.context import AppRole, AuthContext
from app.security.http import RequestBodyLimitMiddleware, SecurityHeadersMiddleware
from app.security.rate_limit import enforce_rate_limit
from app.storage.service import LocalObjectStorage


def _production_environment(monkeypatch):
    values = {
        "APP_ENV": "production",
        "DATABASE_URL": "postgresql+psycopg://app:secret@db:5432/app",
        "REDIS_URL": "redis://:secret@redis:6379/0",
        "CELERY_BROKER_URL": "redis://:secret@redis:6379/0",
        "CELERY_RESULT_BACKEND": "redis://:secret@redis:6379/1",
        "CLERK_SECRET_KEY": "sk_live_valid",
        "CLERK_ALLOWED_ORGANIZATION_ID": "org_valid",
        "CLERK_AUTHORIZED_PARTIES": "https://knowledge.bluitech.co.za",
        "OPENAI_API_KEY": "sk-proj-valid",
        "OPENAI_MODEL": "configured-model",
        "LOCAL_EMBEDDING_MODEL": "sentence-transformers/all-MiniLM-L6-v2",
        "OBJECT_STORAGE_PROVIDER": "r2",
        "R2_ENDPOINT_URL": "https://account.r2.cloudflarestorage.com",
        "R2_BUCKET": "private-bucket",
        "R2_ACCESS_KEY_ID": "access",
        "R2_SECRET_ACCESS_KEY": "secret",
        "CORS_ALLOWED_ORIGINS": "https://knowledge.bluitech.co.za",
        "TRUSTED_HOSTS": "knowledge.bluitech.co.za",
        "RATE_LIMIT_ENABLED": "true",
        "OUTBOX_DISPATCH_MODE": "external",
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)


def test_production_configuration_is_fail_closed(monkeypatch):
    _production_environment(monkeypatch)
    validate_production_environment()
    monkeypatch.setenv("OBJECT_STORAGE_PROVIDER", "local")
    with pytest.raises(ProductionConfigurationError, match="private R2"):
        validate_production_environment()
    monkeypatch.setenv("OBJECT_STORAGE_PROVIDER", "r2")
    monkeypatch.setenv("CLERK_AUTHORIZED_PARTIES", "http://knowledge.bluitech.co.za")
    with pytest.raises(ProductionConfigurationError, match="exact HTTPS"):
        validate_production_environment()


def test_security_headers_and_request_size_limit(monkeypatch):
    monkeypatch.setenv("ENABLE_HSTS", "true")
    app = FastAPI()
    app.add_middleware(RequestBodyLimitMiddleware, max_bytes=8)
    app.add_middleware(SecurityHeadersMiddleware)

    @app.post("/echo")
    def echo():
        return {"ok": True}

    client = TestClient(app)
    response = client.post("/echo", content=b"1234")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["strict-transport-security"].startswith("max-age=")
    assert response.headers["x-request-id"]
    assert client.post("/echo", content=b"123456789").status_code == 413


def test_expensive_request_rate_limit_fails_closed(monkeypatch):
    import app.security.rate_limit as module

    class Pipeline:
        count = 0

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def incr(self, _key):
            Pipeline.count += 1

        def expire(self, *_args, **_kwargs):
            return None

        def execute(self):
            return [Pipeline.count, True]

    class Redis:
        def pipeline(self, transaction=True):
            assert transaction is True
            return Pipeline()

    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setattr(module, "_redis", lambda: Redis())
    context = AuthContext("user", "org", AppRole.MEMBER)
    enforce_rate_limit(context, "ai", 1)
    with pytest.raises(Exception) as denied:
        enforce_rate_limit(context, "ai", 1)
    assert denied.value.status_code == 429


def test_openai_client_disables_automatic_retries(monkeypatch):
    import app.ai.client as module

    captured = {}
    monkeypatch.setattr(module, "OpenAI", lambda **kwargs: captured.update(kwargs) or object())
    monkeypatch.setenv("OPENAI_TIMEOUT_SECONDS", "45")
    module.create_openai_client()
    assert captured == {"timeout": 45.0, "max_retries": 0}


def test_local_storage_inventory_is_scoped_and_ignores_partial_uploads(tmp_path):
    storage = LocalObjectStorage(tmp_path)
    storage.put_bytes("organizations/one/documents/a/original.pdf", b"content", "application/pdf")
    partial = tmp_path / "organizations/one/documents/b/original.pdf.uploading"
    partial.parent.mkdir(parents=True)
    partial.write_bytes(b"partial")
    assert storage.list_keys("organizations/one/") == [
        "organizations/one/documents/a/original.pdf"
    ]


def test_phase51_health_contract_is_exposed():
    from api import app

    paths = app.openapi()["paths"]
    assert {"/api/health", "/api/health/live", "/api/health/ready"} <= set(paths)
