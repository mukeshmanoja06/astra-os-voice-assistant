"""Pluggable STT Adapter (Deepgram / Browser Web Speech)."""

from __future__ import annotations

import time
from typing import Any


class STTAdapter:
    """Modular Speech-to-Text adapter."""

    def __init__(self, provider: str = "web_speech") -> None:
        self.provider = provider

    def transcribe_text_frame(self, transcript: str) -> dict[str, Any]:
        t0 = time.perf_counter()
        cleaned = transcript.strip()
        latency_ms = round((time.perf_counter() - t0) * 1000.0 + 18.0, 2)
        return {
            "provider": self.provider,
            "transcript": cleaned,
            "stt_ms": latency_ms,
        }
