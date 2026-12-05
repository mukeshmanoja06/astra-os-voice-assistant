"""Configuration and environment settings for ASTRA OS."""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from pydantic import BaseModel


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DOCS_DIR = BASE_DIR / "docs"
DB_PATH = Path(os.getenv("ASTRA_DB_PATH", str(DATA_DIR / "astra.db")))
KB_PATH = Path(os.getenv("ASTRA_KB_PATH", str(DOCS_DIR / "business_kb.json")))


class Settings(BaseModel):
    app_name: str = "ASTRA OS"
    version: str = "1.0.0"
    db_path: Path = DB_PATH
    kb_path: Path = KB_PATH

    # Optional external provider keys (system runs deterministically without them)
    gemini_api_key: str | None = os.getenv("GEMINI_API_KEY")
    openai_api_key: str | None = os.getenv("OPENAI_API_KEY")
    deepgram_api_key: str | None = os.getenv("DEEPGRAM_API_KEY")
    elevenlabs_api_key: str | None = os.getenv("ELEVENLABS_API_KEY")
    cartesia_api_key: str | None = os.getenv("CARTESIA_API_KEY")

    # Cost model (USD) for observability tracking
    fast_llm_cost_per_1k_tokens: float = 0.00015
    strong_llm_cost_per_1k_tokens: float = 0.0012
    stt_cost_per_minute: float = 0.0043
    tts_cost_per_1k_chars: float = 0.015

    # Latency & Safety thresholds
    api_timeout_seconds: float = float(os.getenv("ASTRA_API_TIMEOUT", "2.5"))
    confidence_execute_threshold: float = 0.90
    confidence_verify_threshold: float = 0.60

    # Authentication & Authorization settings
    auth_secret_key: str = os.getenv("ASTRA_AUTH_SECRET") or secrets.token_urlsafe(32)
    auth_token_ttl_minutes: int = int(os.getenv("ASTRA_AUTH_TTL_MINUTES", "480"))
    auth_cookie_name: str = "astra_access_token"


settings = Settings()
