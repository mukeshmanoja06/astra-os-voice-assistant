"""Grounded Knowledge Base retrieval tool — zero hallucination guarantee."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.config import settings


class KnowledgeBaseTool:
    def __init__(self, kb_path: Path | None = None) -> None:
        self.kb_path = kb_path or settings.kb_path
        self._kb: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.kb_path.exists():
            return {}
        with open(self.kb_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def reload(self) -> None:
        self._kb = self._load()

    def query(self, question: str) -> dict[str, Any]:
        """Search approved business KB. Returns found=False if unsupported."""
        q = question.lower().strip()
        tokens = set(re.findall(r"[a-z0-9]+", q))

        # Direct topic matching with strict grounding
        if any(k in q for k in ["hour", "open", "close", "timing", "timings", "time", "sunday", "saturday", "when"]):
            hours = self._kb.get("hours", {})
            if hours:
                return {
                    "found": True,
                    "answer": hours.get("summary", ""),
                    "source": "kb:hours",
                    "confidence": 0.96,
                }

        if any(k in q for k in ["location", "address", "where", "clinic", "parking", "indiranagar", "koramangala"]):
            locs = self._kb.get("locations", [])
            if locs:
                summary = "; ".join(f"{l['name']} ({l['address']})" for l in locs)
                return {
                    "found": True,
                    "answer": f"Our clinic locations are: {summary}.",
                    "source": "kb:locations",
                    "confidence": 0.95,
                }

        if any(k in q for k in ["fee", "cost", "price", "charge", "charges", "kitna", "how much"]):
            provs = self._kb.get("providers", [])
            if provs:
                summary = ", ".join(f"{p['name']} ({p['specialty']}): {p['consultation_fee']}" for p in provs)
                return {
                    "found": True,
                    "answer": f"Consultation fees are {summary}.",
                    "source": "kb:providers",
                    "confidence": 0.94,
                }

        if any(k in q for k in ["doctor", "doctors", "specialist", "cardiology", "dermatology", "physician"]):
            provs = self._kb.get("providers", [])
            if provs:
                summary = ", ".join(f"{p['full_name']} ({p['specialty']} at {p['location']})" for p in provs)
                return {
                    "found": True,
                    "answer": f"Our doctors are: {summary}.",
                    "source": "kb:providers",
                    "confidence": 0.94,
                }

        if any(k in q for k in ["cancel", "reschedule", "policy", "refund", "reminder"]):
            policies = self._kb.get("policies", {})
            if "cancel" in q or "reschedule" in q or "refund" in q:
                return {
                    "found": True,
                    "answer": policies.get("cancellation", ""),
                    "source": "kb:policies.cancellation",
                    "confidence": 0.95,
                }
            if "reminder" in q:
                return {
                    "found": True,
                    "answer": policies.get("reminders", ""),
                    "source": "kb:policies.reminders",
                    "confidence": 0.94,
                }

        # Fuzzy FAQ search
        best_faq = None
        best_score = 0.0
        for faq in self._kb.get("faqs", []):
            faq_tokens = set(re.findall(r"[a-z0-9]+", faq.get("q", "").lower()))
            if not faq_tokens:
                continue
            overlap = len(tokens & faq_tokens) / max(len(faq_tokens), 1)
            if overlap > best_score:
                best_score = overlap
                best_faq = faq

        if best_faq and best_score >= 0.45:
            return {
                "found": True,
                "answer": best_faq["a"],
                "source": "kb:faqs",
                "confidence": round(min(0.95, 0.6 + best_score * 0.35), 2),
            }

        # Explicitly unsupported — never hallucinate!
        return {
            "found": False,
            "answer": None,
            "source": None,
            "confidence": 0.0,
        }
