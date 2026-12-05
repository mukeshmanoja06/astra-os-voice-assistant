"""Analytics Agent: reports latency, cost per resolved call, and usage patterns."""

from __future__ import annotations

from typing import Any
from app.tools.observability import ObservabilityTracker


class AnalyticsAgent:
    @staticmethod
    def get_report() -> dict[str, Any]:
        return ObservabilityTracker.get_summary_report()
