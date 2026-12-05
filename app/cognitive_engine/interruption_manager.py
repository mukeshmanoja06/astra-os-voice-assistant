"""Interruption Manager: saves & resumes goals across topic shifts and voice barge-ins."""

from __future__ import annotations

from app.memory.working_memory import SessionWorkingMemory
from app.schemas import SavedInterruption


class InterruptionManager:
    def save_current_goal(self, session: SessionWorkingMemory) -> None:
        state = session.cognitive_state
        if not state.goal or state.task_status == "completed":
            return
        saved = SavedInterruption(
            previous_goal=state.goal,
            conversation_state=state.conversation_phase,
            pending_information=list(state.missing_information),
            slots_collected=dict(session.slots),
        )
        session.interruption_stack.append(saved)

    def has_pending_goal(self, session: SessionWorkingMemory) -> bool:
        return len(session.interruption_stack) > 0

    def pop_previous_goal(self, session: SessionWorkingMemory) -> SavedInterruption | None:
        if not session.interruption_stack:
            return None
        return session.interruption_stack.pop()
