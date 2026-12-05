"""Memory Graph Evolution: dynamic user knowledge graph persisted in SQLite."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.tools.database import get_connection


class MemoryGraph:
    def add_or_update_edge(self, entity: str, relation: str, target: str, confidence: float = 0.85) -> None:
        conn = get_connection()
        try:
            conn.execute(
                """
                INSERT INTO memory_graph (entity, relation, target, confidence, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(entity, relation, target)
                DO UPDATE SET confidence = MAX(confidence, excluded.confidence), updated_at = excluded.updated_at
                """,
                (entity, relation, target, confidence, datetime.utcnow().isoformat()),
            )
            conn.commit()
        finally:
            conn.close()

    def get_entity_edges(self, entity: str) -> list[dict[str, Any]]:
        conn = get_connection()
        try:
            rows = conn.execute(
                "SELECT entity, relation, target, confidence, updated_at FROM memory_graph WHERE LOWER(entity) = LOWER(?) ORDER BY confidence DESC",
                (entity,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def infer_and_evolve(self, entity: str, text: str) -> list[dict[str, Any]]:
        """Infer preferences only when explicitly supported by conversation."""
        lower = text.lower()
        inferred: list[tuple[str, str, float]] = []

        if "evening" in lower or "shaam" in lower or "6 pm" in lower or "7 pm" in lower:
            inferred.append(("prefers", "evening appointments", 0.90))
        elif "morning" in lower or "subah" in lower or "10 am" in lower:
            inferred.append(("prefers", "morning appointments", 0.88))

        if "google calendar" in lower:
            inferred.append(("uses", "Google Calendar", 0.95))
        if "reminder" in lower:
            inferred.append(("wants", "productivity reminders", 0.90))
        if "video" in lower or "online" in lower:
            inferred.append(("prefers", "Video Tele-Consultation", 0.86))

        for rel, target, conf in inferred:
            self.add_or_update_edge(entity, rel, target, conf)

        return self.get_entity_edges(entity)

    def snapshot(self, entity: str | None = None) -> dict[str, Any]:
        conn = get_connection()
        try:
            if entity:
                rows = conn.execute(
                    "SELECT entity, relation, target, confidence FROM memory_graph WHERE LOWER(entity) = LOWER(?)",
                    (entity,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT entity, relation, target, confidence FROM memory_graph ORDER BY updated_at DESC LIMIT 20"
                ).fetchall()
            return {"nodes": [dict(r) for r in rows]}
        finally:
            conn.close()
