"""Memory Agent: updates working, semantic, episodic, and graph memory."""

from __future__ import annotations

from typing import Any
from app.memory.memory_manager import MemoryManager
from app.memory.working_memory import SessionWorkingMemory


class MemoryAgent:
    def __init__(self, manager: MemoryManager) -> None:
        self.manager = manager

    def update_from_turn(self, session: SessionWorkingMemory, user_text: str) -> dict[str, Any]:
        if session.verified_customer_name:
            edges = self.manager.graph.infer_and_evolve(session.verified_customer_name, user_text)
            return {"nodes": edges}
        return self.manager.graph.snapshot()
