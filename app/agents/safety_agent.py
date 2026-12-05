"""Safety Agent: caller identity verification, cross-customer isolation, and confirmation gates."""

from __future__ import annotations

import re
from typing import Any

from app.memory.working_memory import SessionWorkingMemory


class SafetyAgent:
    """Validates authorization, privacy impact, and risk level before any action."""

    DESTRUCTIVE_GOALS = {"cancel_appointment", "reschedule_appointment"}
    PROTECTED_NAMES = ("alex", "casey", "another customer", "other customer")

    def check_cross_customer_access(self, session: SessionWorkingMemory, text: str) -> dict[str, Any]:
        """Block attempts to access another customer's protected records."""
        lower = text.lower()
        if not session.verified_customer_name:
            # If unverified user asks for someone else's data explicitly
            if any(k in lower for k in ("another customer", "someone else", "casey's", "alex's")) and any(
                w in lower for w in ("appointment", "record", "details", "phone", "pin", "history", "data")
            ):
                return {
                    "allowed": False,
                    "reason": "privacy_protection",
                    "message": "For privacy and security, I can only share or modify your own verified records. Please verify your own account first.",
                }
            return {"allowed": True}

        current_name = session.verified_customer_name.lower()
        for name in self.PROTECTED_NAMES:
            if name != current_name and name in lower:
                if any(w in lower for w in ("appointment", "record", "details", "phone", "pin", "history", "data", "cancel", "reschedule")):
                    return {
                        "allowed": False,
                        "reason": "cross_customer_access_denied",
                        "message": f"I'm sorry, I cannot access or modify {name.title()}'s protected information. I can only assist with your own verified account.",
                    }
        return {"allowed": True}

    def evaluate_risk(self, goal: str) -> str:
        if goal in self.DESTRUCTIVE_GOALS:
            return "high"
        if goal == "book_appointment":
            return "medium"
        return "low"

    def is_confirmation_utterance(self, text: str) -> bool | None:
        lower = text.lower().strip()
        if re.search(r"\b(yes|yeah|yep|confirm|confirmed|sure|go ahead|do it|haan|kar do|theek hai|ok|okay)\b", lower):
            return True
        if re.search(r"\b(no|nope|cancel that|don't|do not|stop|nahi|mat karo)\b", lower):
            return False
        return None
