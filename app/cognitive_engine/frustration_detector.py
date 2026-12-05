"""Frustration & Emotional Adaptation Detector."""

from __future__ import annotations

from typing import Any


class FrustrationDetector:
    FRUSTRATION_SIGNALS = (
        "annoying", "useless", "waste of time", "not working", "already told",
        "terrible", "frustrated", "stupid", "human", "manager", "stop", "angry",
    )
    URGENCY_SIGNALS = ("urgent", "asap", "immediately", "emergency", "right now", "today", "jaldi")

    def analyze(self, text: str, barge_in_count: int = 0) -> dict[str, Any]:
        lower = text.lower()
        frustration = 0.0
        for sig in self.FRUSTRATION_SIGNALS:
            if sig in lower:
                frustration += 0.35
        if barge_in_count > 1:
            frustration += 0.2
        frustration = round(min(1.0, frustration), 2)

        urgency = "low"
        if any(sig in lower for sig in self.URGENCY_SIGNALS):
            urgency = "high"
        elif "tomorrow" in lower or "soon" in lower or "kal" in lower:
            urgency = "medium"

        engagement = 0.8 if len(text.split()) > 4 else 0.6

        style = "natural"
        if frustration >= 0.5:
            style = "short_empathetic"
        elif urgency == "high":
            style = "action_oriented"

        return {
            "frustration_level": frustration,
            "engagement_level": engagement,
            "urgency_level": urgency,
            "recommended_style": style,
        }
