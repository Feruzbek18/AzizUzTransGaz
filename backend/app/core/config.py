from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "AI Gas Forecast API"
    app_env: Literal["development", "testing", "production"] = "development"
    api_v1_prefix: str = "/api/v1"
    database_url: str = (
        "postgresql+psycopg://gas_forecast:change-this-password@localhost:5432/gas_forecast"
    )
    jwt_secret_key: SecretStr = SecretStr("development-only-secret-change-before-deploy-32-bytes")
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_access_token_minutes: int = 30
    cors_origins: str = "http://localhost:3000"
    storage_dir: Path = Path("storage")

    @field_validator("jwt_access_token_minutes")
    @classmethod
    def validate_token_lifetime(cls, value: int) -> int:
        if not 1 <= value <= 1440:
            raise ValueError("JWT_ACCESS_TOKEN_MINUTES must be between 1 and 1440")
        return value

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        secret = self.jwt_secret_key.get_secret_value()
        if self.app_env == "production" and (
            len(secret) < 32 or secret.startswith("development-only-")
        ):
            raise ValueError("Production requires a unique JWT secret of at least 32 characters")
        return self

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()