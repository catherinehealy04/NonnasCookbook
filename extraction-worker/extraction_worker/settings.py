from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    model_mode: Literal["stub", "strict"] = "stub"
    environment: str = "development"

    worker_concurrency: int = 1
    max_job_retries: int = 3
    max_pdf_pages: int = 10

    ocr_timeout_seconds: float = 60.0
    llm_timeout_seconds: float = 90.0
    embed_timeout_seconds: float = 30.0
    shutdown_timeout_seconds: float = 300.0

    health_port: int = 8092
    health_bind: str = "127.0.0.1"

    classifier_threshold: float = 0.5
    auto_accept_threshold: float = 0.85
    circuit_breaker_failure_threshold: int = 5
    circuit_breaker_cooldown_seconds: float = 60.0

    embedding_model: str = ""
    classifier_version: str = ""

    database_url_readonly: str = ""
    redis_url: str = ""
    ollama_base_url: str = ""
    u1_internal_base_url: str = ""
    internal_token: str = ""
    storage_root: Path = Path("/storage")

    log_format: Literal["json", "console"] = "json"
    log_level: str = "INFO"

    model_artefacts_path: Path = Path("/artefacts")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
