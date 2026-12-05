"""Reflection Agent: evaluates turn quality and logs improvement signals."""

from __future__ import annotations

from app.cognitive_engine.reflection_engine import ReflectionEngine
from app.schemas import CognitiveState, SelfReflection


class ReflectionAgent:
    @staticmethod
    def reflect(
        state: CognitiveState,
        verified_backend: bool,
        hallucinated: bool = False,
        escalated: bool = False,
    ) -> SelfReflection:
        return ReflectionEngine.evaluate(
            state=state,
            verified_backend=verified_backend,
            hallucinated=hallucinated,
            escalated=escalated,
        )
