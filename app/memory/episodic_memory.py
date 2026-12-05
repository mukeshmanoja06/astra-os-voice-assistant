"""Episodic Memory: stores and retrieves past call transcripts."""

from __future__ import annotations

import json
from typing import Any

from app.tools.database import get_connection


class EpisodicMemory:
    def get_recent_episodes(self, customer_id: str, limit: int = 3) -> list[dict[str, Any]]:
        conn = get_connection()
        try:
            rows = conn.execute(
                "SELECT session_id, outcome, escalated, failure_reason, created_at, turns_json FROM call_transcripts WHERE customer_id = ? ORDER BY created_at DESC LIMIT ?",
                (customer_id, limit),
            ).fetchall()
            result = []
            for r in rows:
                item = dict(r)
                item["turns"] = json.loads(item.pop("turns_json", "[]"))
                result.append(item)
            return result
        finally:
            conn.close()
