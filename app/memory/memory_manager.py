"""Unified Memory Manager coordinating Working, Episodic, Semantic, and Graph memory."""

from __future__ import annotations

from typing import Any

from app.cognitive_engine.memory_graph import MemoryGraph
from app.memory.episodic_memory import EpisodicMemory
from app.memory.semantic_memory import SemanticMemory
from app.memory.working_memory import SessionWorkingMemory


class MemoryManager:
    def __init__(self) -> None:
        self._sessions: dict[str, SessionWorkingMemory] = {}
        self.episodic = EpisodicMemory()
        self.semantic = SemanticMemory()
        self.graph = MemoryGraph()

    def get_session(self, session_id: str) -> SessionWorkingMemory:
        if session_id not in self._sessions:
            self._sessions[session_id] = SessionWorkingMemory(session_id=session_id)
        return self._sessions[session_id]

    def load_customer_context(self, session: SessionWorkingMemory, customer_id: str, customer_name: str) -> dict[str, Any]:
        prefs = self.semantic.get_preferences(customer_id)
        episodes = self.episodic.get_recent_episodes(customer_id)
        graph_edges = self.graph.get_entity_edges(customer_name)
        session.cognitive_state.user_preferences = prefs
        return {
            "preferences": prefs,
            "recent_episodes": episodes,
            "graph_edges": graph_edges,
        }
