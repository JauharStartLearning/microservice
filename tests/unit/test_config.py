import traceback

import pytest
from pydantic import ValidationError

from app.core.config import Settings


@pytest.mark.parametrize("environment", ["dev", "staging", "prod"])
def test_bypass_forbidden_outside_local(environment):
    with pytest.raises(ValidationError, match="AUTH_DEV_BYPASS"):
        Settings(_env_file=None, app_env=environment, auth_dev_bypass=True)


@pytest.mark.parametrize(
    "overrides",
    [
        {"app_env": "prod"},
        {"app_env": "prod", "gateway_shared_secret": " "},
        {"app_env": "prod", "app_debug": True, "gateway_shared_secret": "a-secret"},
        {"api_prefix": "api"},
        {"api_prefix": "/api/"},
        {"database_url": "not-a-url"},
        {"database_url": "sqlite+aiosqlite:///:memory:"},
        {"database_url": "mariadb+asyncmy://localhost/database"},
        {"db_pool_recycle": 600, "db_wait_timeout": 600},
        {"gateway_header_secret": "X-Consumer-ID"},
        {"gateway_header_secret": "invalid header"},
    ],
)
def test_configuration_rejects_unsafe_values(overrides):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **overrides)


def test_safe_production_and_fallback_url():
    settings = Settings(
        _env_file=None,
        app_env="prod",
        gateway_shared_secret="private-secret",
        database_url="mariadb+aiomysql://u:p@db/test?charset=utf8mb4",
    )
    assert "private-secret" not in repr(settings)
    assert "u:p" not in repr(settings)


def test_environment_lists(monkeypatch):
    monkeypatch.setenv("AUTH_DEV_GROUPS", '["products:write","admin"]')
    monkeypatch.setenv("CORS_ORIGINS", '["https://example.test"]')
    settings = Settings(_env_file=None)
    assert settings.auth_dev_groups == ["products:write", "admin"]
    assert settings.cors_origins == ["https://example.test"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"database_url": "mariadb+asyncmy://user:AUDIT_PASSWORD@db/catalog"},
        {"app_env": "prod", "app_debug": True, "gateway_shared_secret": "AUDIT_SECRET"},
    ],
)
def test_settings_validation_errors_hide_credentials(overrides):
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, **overrides)
    output = "".join(traceback.format_exception(error.value))
    assert "AUDIT_PASSWORD" not in output
    assert "AUDIT_SECRET" not in output
    assert "input_value=" not in output
    assert "Value error" in output
