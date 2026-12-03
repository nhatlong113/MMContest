"""Runtime configuration from environment variables (see .env.example)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str = f"sqlite:///{REPO_ROOT / 'backend' / 'smartmarket.db'}"
    data_dir: Path = REPO_ROOT / "data"
    models_dir: Path = REPO_ROOT / "models"
    frontend_dist: Path = REPO_ROOT / "frontend" / "dist"

    # LLM (Gemini). Empty key => rule-based fallback only (labelled in UI).
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"
    llm_mode: str = "live"  # live | replay | off
    llm_timeout_s: float = 5.0
    llm_calls_per_minute_per_session: int = 6

    default_seed: int = 20261210
    session_ttl_hours: int = 24
    requests_per_minute_per_session: int = 60
    cookie_secure: bool = False


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
