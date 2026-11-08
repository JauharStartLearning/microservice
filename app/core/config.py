import re
from typing import Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    app_name: str = "Products Service"
    app_env: Literal["local", "dev", "staging", "prod"] = "local"
    app_debug: bool = False
    api_prefix: str = "/api/v1"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    database_url: SecretStr = SecretStr(
        "mariadb+asyncmy://starter:local-db-password@mariadb:3306/starter?charset=utf8mb4"
    )
    db_pool_size: int = Field(default=5, ge=1)
    db_max_overflow: int = Field(default=10, ge=0)
    db_pool_recycle: int = Field(default=300, ge=1)
    db_wait_timeout: int = Field(default=600, ge=2)
    db_connect_timeout: int = Field(default=5, ge=1)
    db_ready_timeout: float = Field(default=2, gt=0)
    gateway_shared_secret: SecretStr | None = None
    gateway_header_secret: str = "X-Gateway-Secret"
    gateway_header_consumer_id: str = "X-Consumer-ID"
    gateway_header_username: str = "X-Consumer-Username"
    gateway_header_custom_id: str = "X-Consumer-Custom-ID"
    gateway_header_credential_id: str = "X-Credential-Identifier"
    gateway_header_anonymous: str = "X-Anonymous-Consumer"
    gateway_header_groups: str = "X-Consumer-Groups"
    auth_dev_bypass: bool = False
    auth_dev_consumer_id: str = Field(default="local-developer", min_length=1, max_length=255)
    auth_dev_groups: list[str] = Field(default_factory=lambda: ["products:write"])
    cors_origins: list[str] = Field(default_factory=list)

    @field_validator("api_prefix")
    @classmethod
    def validate_prefix(cls, value: str) -> str:
        if not value.startswith("/") or value.endswith("/"):
            raise ValueError("API_PREFIX must start with / and must not end with /")
        return value

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr) -> SecretStr:
        try:
            url = make_url(value.get_secret_value())
        except Exception as exc:
            raise ValueError("DATABASE_URL must be a valid MariaDB async URL") from exc
        if url.drivername not in {"mariadb+asyncmy", "mariadb+aiomysql"}:
            raise ValueError("Use mariadb+asyncmy or mariadb+aiomysql")
        if not url.database or url.query.get("charset") != "utf8mb4":
            raise ValueError("DATABASE_URL must include a database and charset=utf8mb4")
        return value

    @model_validator(mode="after")
    def validate_environment(self) -> Self:
        if self.auth_dev_bypass and self.app_env != "local":
            raise ValueError("AUTH_DEV_BYPASS is only allowed in APP_ENV=local")
        secret = self.gateway_shared_secret
        if secret is not None and not secret.get_secret_value().strip():
            self.gateway_shared_secret = None
        if self.app_env == "prod" and (self.app_debug or self.gateway_shared_secret is None):
            raise ValueError("Production requires APP_DEBUG=false and GATEWAY_SHARED_SECRET")
        if self.db_pool_recycle >= self.db_wait_timeout:
            raise ValueError("DB_POOL_RECYCLE must be less than DB_WAIT_TIMEOUT")
        headers = [
            self.gateway_header_secret,
            self.gateway_header_consumer_id,
            self.gateway_header_username,
            self.gateway_header_custom_id,
            self.gateway_header_credential_id,
            self.gateway_header_anonymous,
            self.gateway_header_groups,
        ]
        if any(not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", h) for h in headers):
            raise ValueError("Gateway header names must be valid HTTP tokens")
        if len({h.lower() for h in headers}) != len(headers):
            raise ValueError("Gateway header names must be distinct")
        return self
