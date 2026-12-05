"""Planner Agent: creates structured execution plans for each goal."""

from __future__ import annotations


class PlannerAgent:
    PLANS: dict[str, list[str]] = {
        "book_appointment": [
            "Verify caller identity",
            "Gather provider, date, time, and type",
            "Check slot availability",
            "Execute deterministic booking",
            "Sync calendar & schedule reminder via MCP",
        ],
        "reschedule_appointment": [
            "Verify caller identity",
            "Identify existing appointment",
            "Gather new date and time",
            "Confirm destructive change",
            "Execute atomic reschedule",
        ],
        "cancel_appointment": [
            "Verify caller identity",
            "Identify existing appointment",
            "Confirm cancellation",
            "Execute atomic cancellation",
        ],
        "kb_query": [
            "Query approved knowledge base",
            "Verify grounded answer",
            "Return concise voice response",
        ],
        "human_handoff": [
            "Compile concise call summary",
            "Attempt live human transfer",
            "Provide callback fallback if unavailable",
        ],
    }

    def get_plan(self, goal: str) -> list[str]:
        return self.PLANS.get(goal, ["Understand intent", "Respond helpfully"])
