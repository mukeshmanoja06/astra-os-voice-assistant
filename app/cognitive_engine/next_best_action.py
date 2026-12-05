"""Next Best Action Engine: computes the single action moving user closest to success."""

from __future__ import annotations


class NextBestActionEngine:
    @staticmethod
    def compute(goal: str, missing: list[str], requires_confirmation: bool, task_completed: bool) -> str:
        if task_completed:
            return "Offer calendar sync or reminder setup"
        if requires_confirmation:
            return "Ask explicit user confirmation before executing sensitive change"
        if missing:
            return f"Ask for {missing[0]}"
        if goal == "book_appointment":
            return "Verify availability and execute booking API"
        if goal == "reschedule_appointment":
            return "Confirm and execute reschedule API"
        if goal == "cancel_appointment":
            return "Confirm and execute cancellation API"
        if goal == "human_handoff":
            return "Escalate with concise call summary"
        return "Respond concisely from verified knowledge"
