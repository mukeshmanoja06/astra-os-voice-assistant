"""Goal Tracker: monitors active goal, progress %, and goal completion."""

from __future__ import annotations

from typing import Any
from app.schemas import CognitiveState


GOAL_REQUIRED_SLOTS: dict[str, list[str]] = {
    "book_appointment": ["provider", "date", "time_slot", "appointment_type"],
    "reschedule_appointment": ["appointment_id", "new_date", "new_time_slot"],
    "cancel_appointment": ["appointment_id"],
    "kb_query": [],
    "human_handoff": [],
}


class GoalTracker:
    def update(
        self,
        state: CognitiveState,
        goal: str,
        slots: dict[str, Any],
        missing: list[str],
        task_completed: bool = False,
    ) -> CognitiveState:
        state.goal = goal
        required = GOAL_REQUIRED_SLOTS.get(goal, [])
        if task_completed:
            state.goal_completion_percentage = 100
            state.task_status = "completed"
            state.conversation_phase = "closing"
            if goal and goal not in state.completed_tasks:
                state.completed_tasks.append(goal)
            state.pending_tasks = [t for t in state.pending_tasks if t != goal]
        elif required:
            filled = sum(1 for k in required if slots.get(k))
            pct = int((filled / len(required)) * 85)
            state.goal_completion_percentage = max(15, pct)
            state.task_status = "in_progress"
            state.conversation_phase = "gathering" if missing else "confirming"
        else:
            state.goal_completion_percentage = 50
            state.task_status = "in_progress"
            state.conversation_phase = "answering"
        state.missing_information = missing
        return state
