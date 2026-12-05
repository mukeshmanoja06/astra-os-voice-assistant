"""Escalation Agent: handles human handoff with concise call summary and fallback."""

from __future__ import annotations

from typing import Any

from app.memory.working_memory import SessionWorkingMemory


class EscalationAgent:
    def __init__(self, human_agent_available: bool = True) -> None:
        self.human_agent_available = human_agent_available

    def build_handoff_summary(self, session: SessionWorkingMemory, reason: str) -> str:
        customer = session.verified_customer_name or "Unverified Caller"
        goal = session.cognitive_state.goal or "General Inquiry"
        slots = ", ".join(f"{k}={v}" for k, v in session.slots.items() if v) or "None"
        last_user = next((t["text"] for t in reversed(session.turns) if t["role"] == "user"), "N/A")
        return (
            f"Caller: {customer} | Goal: {goal} | Slots: {slots} | "
            f"Frustration: {session.cognitive_state.frustration_score} | "
            f"Reason: {reason} | Last utterance: '{last_user}'"
        )

    def escalate(self, session: SessionWorkingMemory, reason: str) -> dict[str, Any]:
        summary = self.build_handoff_summary(session, reason)
        if self.human_agent_available:
            return {
                "transferred": True,
                "summary": summary,
                "message": "I'm connecting you to a human specialist right now and sharing a summary of our conversation so you don't have to repeat yourself.",
            }
        return {
            "transferred": False,
            "summary": summary,
            "message": "Our human specialists are currently unavailable. I've logged your request with high priority and scheduled an immediate callback within 15 minutes.",
        }
