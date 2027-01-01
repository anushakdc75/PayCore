from functools import lru_cache
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")
    app_name: str = "PayCore"
    environment: str = "development"
    database_url: str = "sqlite+pysqlite:///:memory:"
    redis_url: str = "redis://localhost:6379/0"
    jwt_secret: SecretStr = Field(default=SecretStr("development-only-secret-change-this-32-byte-key"))
    jwt_issuer: str = "paycore"
    jwt_audience: str = "paycore-api"
    log_level: str = "INFO"
    rate_limit_per_minute: int = Field(default=120, ge=1, le=100000)
    metrics_enabled: bool = True
    redis_rate_limit_enabled: bool = False
    redis_worker_lease_enabled: bool = False

    @model_validator(mode="after")
    def validate_production_secrets(self):
        if self.environment.lower() in {"production", "prod"}:
            secret = self.jwt_secret.get_secret_value()
            if len(secret) < 32 or secret.startswith("development-only"):
                raise ValueError("Production requires a unique JWT_SECRET of at least 32 characters")
        return self

@lru_cache
def get_settings() -> Settings:
    return Settings()
