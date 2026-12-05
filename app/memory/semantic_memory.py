"""Semantic Memory: user facts and long-term preferences."""

from __future__ import annotations

import json
from typing import Any

from app.tools.database import get_connection


class SemanticMemory:
    def get_preferences(self, customer_id: str) -> dict[str, Any]:
        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT preferences_json FROM customers WHERE id = ?",
                (customer_id,),
            ).fetchone()
            if not row or not row["preferences_json"]:
                return {}
            return json.loads(row["preferences_json"])
        finally:
            conn.close()

    def update_preference(self, customer_id: str, key: str, value: Any) -> dict[str, Any]:
        prefs = self.get_preferences(customer_id)
        prefs[key] = value
        conn = get_connection()
        try:
            conn.execute(
                "UPDATE customers SET preferences_json = ? WHERE id = ?",
                (json.dumps(prefs), customer_id),
            )
            conn.commit()
            return prefs
        finally:
            conn.close()
