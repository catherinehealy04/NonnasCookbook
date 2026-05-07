from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Database
    database_url: str
    database_url_raw: str  # postgresql:// DSN for asyncpg.connect() health probe

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Auth
    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    jwt_expire_hours: int = 8

    # Internal token (X-Internal-Token header for /internal/* endpoints)
    internal_token: str

    # CORS — comma-separated list of allowed origins
    cors_origins_raw: str = "http://localhost:4200"

    @field_validator("cors_origins_raw")
    @classmethod
    def must_not_be_wildcard(cls, v: str) -> str:
        if "*" in v:
            raise ValueError("CORS wildcard origin is not permitted (SECURITY-08)")
        return v

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_origins_raw.split(",") if o.strip()]

    # Logging
    log_format: str = "console"  # "json" or "console"
    log_level: str = "INFO"

    # Storage
    storage_root: Path = Path("/app/scans")

    # Upload limits
    max_upload_bytes: int = 52_428_800  # 50 MB
    max_upload_files: int = 10

    # SQLAlchemy echo (True when debugging)
    sqlalchemy_echo: bool = False

    # Body size limit (read from shared_contracts at runtime in main.py)
    max_payload_bytes: int = 1_048_576  # 1 MB — matches shared_contracts.MAX_PAYLOAD_BYTES


@lru_cache
def get_settings() -> Settings:
    return Settings()
