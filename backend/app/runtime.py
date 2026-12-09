from __future__ import annotations

import os
from urllib.parse import urlparse


class ProductionConfigurationError(RuntimeError):
    """Raised when a production process would start with unsafe configuration."""


def is_production() -> bool:
    return os.getenv("APP_ENV", "development").strip().lower() == "production"


def comma_separated(name: str, default: str = "") -> list[str]:
    return [value.strip() for value in os.getenv(name, default).split(",") if value.strip()]


def _is_placeholder(value: str) -> bool:
    lowered = value.lower()
    return any(marker in lowered for marker in ("replace_me", "changeme", "local_dev_password", "example.com"))


def validate_production_environment() -> None:
    if not is_production():
        return

    required = (
        "DATABASE_URL",
        "REDIS_URL",
        "CELERY_BROKER_URL",
        "CELERY_RESULT_BACKEND",
        "CLERK_SECRET_KEY",
        "CLERK_ALLOWED_ORGANIZATION_ID",
        "CLERK_AUTHORIZED_PARTIES",
        "OPENAI_API_KEY",
        "OPENAI_MODEL",
        "LOCAL_EMBEDDING_MODEL",
    )
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        raise ProductionConfigurationError(
            f"Missing required production settings: {', '.join(sorted(missing))}"
        )

    unsafe = [name for name in required if _is_placeholder(os.environ[name])]
    if unsafe:
        raise ProductionConfigurationError(
            f"Placeholder production settings are not permitted: {', '.join(sorted(unsafe))}"
        )

    if os.getenv("OBJECT_STORAGE_PROVIDER", "local").lower() != "r2":
        raise ProductionConfigurationError("Production object storage must use the private R2 adapter")
    r2_required = ("R2_ENDPOINT_URL", "R2_BUCKET", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY")
    missing_r2 = [name for name in r2_required if not os.getenv(name)]
    if missing_r2:
        raise ProductionConfigurationError(
            f"Missing required private R2 settings: {', '.join(sorted(missing_r2))}"
        )

    origins = comma_separated("CORS_ALLOWED_ORIGINS")
    parties = comma_separated("CLERK_AUTHORIZED_PARTIES")
    if not origins:
        raise ProductionConfigurationError("CORS_ALLOWED_ORIGINS must contain the exact production origin")
    for name, values in (("CORS_ALLOWED_ORIGINS", origins), ("CLERK_AUTHORIZED_PARTIES", parties)):
        for value in values:
            parsed = urlparse(value)
            if parsed.scheme != "https" or not parsed.netloc or "*" in value:
                raise ProductionConfigurationError(f"{name} must contain exact HTTPS origins only")

    trusted_hosts = comma_separated("TRUSTED_HOSTS")
    if not trusted_hosts or any("*" in host for host in trusted_hosts):
        raise ProductionConfigurationError("TRUSTED_HOSTS must contain exact production hostnames")
    if os.getenv("RATE_LIMIT_ENABLED", "false").lower() != "true":
        raise ProductionConfigurationError("RATE_LIMIT_ENABLED must be true in production")
    if os.getenv("OUTBOX_DISPATCH_MODE", "inline").lower() != "external":
        raise ProductionConfigurationError("OUTBOX_DISPATCH_MODE must be external in production")

