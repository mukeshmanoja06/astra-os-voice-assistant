"""Self-Reflection Engine: evaluates each response for quality and improvement opportunities."""

from __future__ import annotations

from app.schemas import CognitiveState, SelfReflection


class ReflectionEngine:
    @staticmethod
    def evaluate(
        state: CognitiveState,
        verified_backend: bool,
        hallucinated: bool = False,
        escalated: bool = False,
    ) -> SelfReflection:
        goal_progress = round(state.goal_completion_percentage / 100.0, 2)
        understanding_acc = round(state.confidence_score, 2)
        quality = 0.95
        opportunity = "None — optimal turn."

        if hallucinated:
            quality = 0.1
            opportunity = "Block unsupported answer and ground strictly in KB."
        elif not verified_backend:
            quality = 0.6
            opportunity = "Backend API failed or timed out; ensure graceful recovery & fallback."
        elif escalated:
            quality = 0.75
            opportunity = "Review escalation transcript for potential KB/skill gap."
        elif state.frustration_score >= 0.5:
            quality = 0.78
            opportunity = "Keep response ultra-concise and prioritize direct resolution."

        return SelfReflection(
            goal_progress=goal_progress,
            understanding_accuracy=understanding_acc,
            missing_information=list(state.missing_information),
            response_quality=quality,
            improvement_opportunity=opportunity,
        )
