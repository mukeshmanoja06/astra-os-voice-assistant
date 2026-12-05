"""Core Pydantic schemas for ASTRA OS cognitive state, workflows, and observability."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field


class CognitiveState(BaseModel):
    goal: str = ""
    goal_completion_percentage: int = 0
    confidence_score: float = 0.0
    conversation_phase: str = "greeting"
    task_status: str = "idle"
    missing_information: list[str] = Field(default_factory=list)
    user_preferences: dict[str, Any] = Field(default_factory=dict)
    frustration_score: float = 0.0
    engagement_level: float = 0.5
    urgency_level: str = "low"  # low, medium, high
    risk_level: str = "low"  # low, medium, high
    next_best_action: str = "Listen to user intent"
    pending_tasks: list[str] = Field(default_factory=list)
    completed_tasks: list[str] = Field(default_factory=list)


class SavedInterruption(BaseModel):
    previous_goal: str
    conversation_state: str
    pending_information: list[str] = Field(default_factory=list)
    slots_collected: dict[str, Any] = Field(default_factory=dict)


class SelfReflection(BaseModel):
    goal_progress: float = 0.0
    understanding_accuracy: float = 0.0
    missing_information: list[str] = Field(default_factory=list)
    response_quality: float = 0.0
    improvement_opportunity: str = ""


class TurnMetrics(BaseModel):
    turn_id: str
    session_id: str
    timestamp: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    intent: str = ""
    model_tier: Literal["fast", "strong", "deterministic"] = "fast"
    stt_ms: float = 0.0
    llm_ms: float = 0.0
    tool_ms: float = 0.0
    tts_first_audio_ms: float = 0.0
    total_turn_ms: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    tts_chars: int = 0
    estimated_cost_usd: float = 0.0
    barge_in_detected: bool = False
    verified_backend: bool = True
    escalated: bool = False


class AgentResponse(BaseModel):
    session_id: str
    response_text: str
    voice_ssml: str | None = None
    cognitive_state: CognitiveState
    reflection: SelfReflection
    actions_executed: list[dict[str, Any]] = Field(default_factory=list)
    requires_confirmation: bool = False
    requires_verification: bool = False
    escalated_to_human: bool = False
    handoff_summary: str | None = None
    metrics: TurnMetrics
    proactive_offer: str | None = None
    memory_graph_snapshot: dict[str, Any] = Field(default_factory=dict)
