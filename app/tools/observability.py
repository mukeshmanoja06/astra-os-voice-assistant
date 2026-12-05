"""Observability, Latency (P95), and Cost per Successfully Resolved Call tracker."""

from __future__ import annotations

import math
import uuid
from datetime import datetime
from typing import Any

from app.config import settings
from app.schemas import TurnMetrics
from app.tools.database import get_connection


class ObservabilityTracker:
    """Persists turn metrics and computes hackathon KPIs."""

    @staticmethod
    def estimate_cost(
        model_tier: str,
        input_tokens: int,
        output_tokens: int,
        stt_seconds: float,
        tts_chars: int,
    ) -> float:
        if model_tier == "deterministic":
            llm_cost = 0.0
        elif model_tier == "strong":
            llm_cost = ((input_tokens + output_tokens) / 1000.0) * settings.strong_llm_cost_per_1k_tokens
        else:
            llm_cost = ((input_tokens + output_tokens) / 1000.0) * settings.fast_llm_cost_per_1k_tokens

        stt_cost = (stt_seconds / 60.0) * settings.stt_cost_per_minute
        tts_cost = (tts_chars / 1000.0) * settings.tts_cost_per_1k_chars
        return round(llm_cost + stt_cost + tts_cost, 6)

    @staticmethod
    def record_turn(metrics: TurnMetrics) -> None:
        conn = get_connection()
        try:
            conn.execute(
                """
                INSERT INTO turn_metrics
                (id, session_id, intent, model_tier, total_turn_ms, estimated_cost_usd, verified_backend, escalated, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    metrics.turn_id or str(uuid.uuid4()),
                    metrics.session_id,
                    metrics.intent,
                    metrics.model_tier,
                    metrics.total_turn_ms,
                    metrics.estimated_cost_usd,
                    1 if metrics.verified_backend else 0,
                    1 if metrics.escalated else 0,
                    metrics.timestamp,
                ),
            )
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def record_call_transcript(
        session_id: str,
        customer_id: str | None,
        turns: list[dict[str, Any]],
        outcome: str,
        escalated: bool = False,
        failure_reason: str | None = None,
    ) -> None:
        import json

        conn = get_connection()
        try:
            conn.execute(
                """
                INSERT INTO call_transcripts
                (id, session_id, customer_id, turns_json, outcome, escalated, failure_reason, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"tr_{uuid.uuid4().hex[:8]}",
                    session_id,
                    customer_id,
                    json.dumps(turns),
                    outcome,
                    1 if escalated else 0,
                    failure_reason,
                    datetime.utcnow().isoformat(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def get_summary_report() -> dict[str, Any]:
        conn = get_connection()
        try:
            rows = conn.execute("SELECT * FROM turn_metrics ORDER BY created_at DESC").fetchall()
            transcripts = conn.execute("SELECT * FROM call_transcripts").fetchall()
            latencies = sorted([r["total_turn_ms"] for r in rows if r["total_turn_ms"] is not None])
            total_cost = sum(r["estimated_cost_usd"] or 0.0 for r in rows)
            total_turns = len(rows)

            resolved_calls = sum(1 for t in transcripts if t["outcome"] == "resolved")
            total_calls = len(transcripts)

            p50 = latencies[len(latencies) // 2] if latencies else 0.0
            p95_idx = min(len(latencies) - 1, math.ceil(len(latencies) * 0.95) - 1) if latencies else 0
            p95 = latencies[p95_idx] if latencies else 0.0

            cost_per_resolved_call = (total_cost / resolved_calls) if resolved_calls > 0 else total_cost

            return {
                "total_turns": total_turns,
                "total_calls": total_calls,
                "resolved_calls": resolved_calls,
                "p50_turn_ms": round(p50, 2),
                "p95_turn_ms": round(p95, 2),
                "total_cost_usd": round(total_cost, 6),
                "cost_per_successfully_resolved_call_usd": round(cost_per_resolved_call, 6),
                "verified_backend_rate": round(
                    sum(1 for r in rows if r["verified_backend"] == 1) / max(total_turns, 1), 3
                ),
            }
        finally:
            conn.close()
