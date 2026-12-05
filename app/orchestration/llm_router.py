"""Model Router: routes routine turns to fast/deterministic path and complex turns to stronger model."""

from __future__ import annotations

from typing import Literal


class LLMRouter:
    """Routes turns to keep P95 latency <= 2.0s and minimize Cost per Resolved Call."""

    @staticmethod
    def select_tier(intent: str, ambiguity_count: int, frustration: float) -> Literal["deterministic", "fast", "strong"]:
        if intent in ("greeting", "kb_query") and ambiguity_count == 0:
            return "deterministic"
        if frustration >= 0.6 or ambiguity_count >= 3:
            return "strong"
        return "fast"
