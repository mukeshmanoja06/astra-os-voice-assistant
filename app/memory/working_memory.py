"""Working Memory: holds active session conversation turns, slots, and verification state."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.schemas import CognitiveState, SavedInterruption


@dataclass
class SessionWorkingMemory:
    session_id: str
    turns: list[dict[str, str]] = field(default_factory=list)
    slots: dict[str, Any] = field(default_factory=dict)
    verified_customer_id: str | None = None
    verified_customer_name: str | None = None
    pending_verification_identifier: str | None = None
    pending_confirmation_action: dict[str, Any] | None = None
    interruption_stack: list[SavedInterruption] = field(default_factory=list)
    cognitive_state: CognitiveState = field(default_factory=CognitiveState)
    speaking_active: bool = False
    barge_in_count: int = 0

    def add_turn(self, role: str, text: str) -> None:
        self.turns.append({"role": role, "text": text})
        # Context compression: keep full recent window (last 12 turns)
        if len(self.turns) > 12:
            self.turns = self.turns[-12:]

    def get_compressed_context(self) -> str:
        return "\n".join(f"{t['role']}: {t['text']}" for t in self.turns[-6:])
