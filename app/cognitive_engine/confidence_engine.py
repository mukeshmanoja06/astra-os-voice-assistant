"""Confidence Engine: >90% execute, 60-90% verify, <60% clarify."""

from __future__ import annotations

from typing import Literal
from app.config import settings


class ConfidenceEngine:
    @staticmethod
    def decide(confidence: float) -> Literal["execute", "verify", "clarify"]:
        if confidence >= settings.confidence_execute_threshold:
            return "execute"
        if confidence >= settings.confidence_verify_threshold:
            return "verify"
        return "clarify"
