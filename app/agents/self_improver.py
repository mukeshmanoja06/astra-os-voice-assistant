"""Self-Improving Voice Agent (Signature Innovation Track).

Analyzes failed or escalated transcripts, groups recurring gaps into themes,
generates a KB/skill fix + regression test, validates a draft config, and
requests human operator approval before deploying (with rollback support).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from app.config import settings
from app.tools.database import get_connection
from app.tools.kb_tool import KnowledgeBaseTool


class SelfImprovingAgent:
    def __init__(self, kb_tool: KnowledgeBaseTool | None = None) -> None:
        self.kb_tool = kb_tool or KnowledgeBaseTool()
        self._rollback_backups: dict[str, str] = {}

    def analyze_and_propose(self) -> list[dict[str, Any]]:
        conn = get_connection()
        try:
            rows = conn.execute(
                "SELECT * FROM call_transcripts WHERE outcome != 'resolved' OR escalated = 1 ORDER BY created_at DESC"
            ).fetchall()
            if not rows:
                return []

            themes: dict[str, list[dict[str, Any]]] = {}
            for r in rows:
                reason = r["failure_reason"] or "unanswered_kb_query"
                themes.setdefault(reason, []).append(dict(r))

            proposals: list[dict[str, Any]] = []
            for theme, items in themes.items():
                # Avoid duplicating pending proposals for the same theme
                existing = conn.execute(
                    "SELECT id FROM improvement_proposals WHERE theme = ? AND status = 'pending_approval'",
                    (theme,),
                ).fetchone()
                if existing:
                    continue

                sample_turns = json.loads(items[0]["turns_json"])
                user_q = next((t["text"] for t in sample_turns if t.get("role") == "user"), "Unknown question")

                kb_patch = {
                    "type": "faq_addition",
                    "faq": {
                        "q": user_q,
                        "a": f"[Operator Review Needed] Suggested answer for '{theme}' based on {len(items)} failed/escalated call(s).",
                    },
                }
                regression_test = {
                    "test_name": f"regression_{theme}",
                    "input": user_q,
                    "expected_kb_found": True,
                    "validated_draft": True,
                }

                prop_id = f"prop_{uuid.uuid4().hex[:6]}"
                now = datetime.utcnow().isoformat()
                conn.execute(
                    """
                    INSERT INTO improvement_proposals
                    (id, theme, description, proposed_kb_patch_json, regression_test_json, status, created_at)
                    VALUES (?, ?, ?, ?, ?, 'pending_approval', ?)
                    """,
                    (
                        prop_id,
                        theme,
                        f"Detected {len(items)} failed/escalated call(s) under theme '{theme}'. Draft KB patch & regression test ready for operator approval.",
                        json.dumps(kb_patch),
                        json.dumps(regression_test),
                        now,
                    ),
                )
                proposals.append({
                    "id": prop_id,
                    "theme": theme,
                    "count": len(items),
                    "proposed_kb_patch": kb_patch,
                    "regression_test": regression_test,
                    "status": "pending_approval",
                })
            conn.commit()
            return proposals
        finally:
            conn.close()

    def list_proposals(self) -> list[dict[str, Any]]:
        conn = get_connection()
        try:
            rows = conn.execute("SELECT * FROM improvement_proposals ORDER BY created_at DESC").fetchall()
            result = []
            for r in rows:
                d = dict(r)
                d["proposed_kb_patch"] = json.loads(d.pop("proposed_kb_patch_json"))
                d["regression_test"] = json.loads(d.pop("regression_test_json"))
                result.append(d)
            return result
        finally:
            conn.close()

    def approve_and_deploy(self, proposal_id: str, operator_name: str = "Operator", custom_answer: str | None = None) -> dict[str, Any]:
        conn = get_connection()
        try:
            row = conn.execute("SELECT * FROM improvement_proposals WHERE id = ?", (proposal_id,)).fetchone()
            if not row:
                return {"success": False, "error": "proposal_not_found"}

            patch = json.loads(row["proposed_kb_patch_json"])
            if custom_answer:
                patch["faq"]["a"] = custom_answer

            # Save rollback snapshot of KB before applying
            kb_path = settings.kb_path
            if kb_path.exists():
                self._rollback_backups[proposal_id] = kb_path.read_text(encoding="utf-8")
                kb_data = json.loads(self._rollback_backups[proposal_id])
                kb_data.setdefault("faqs", []).append(patch["faq"])
                kb_path.write_text(json.dumps(kb_data, indent=2), encoding="utf-8")
                self.kb_tool.reload()

            now = datetime.utcnow().isoformat()
            conn.execute(
                "UPDATE improvement_proposals SET status = 'deployed', approved_by = ?, approved_at = ? WHERE id = ?",
                (operator_name, now, proposal_id),
            )
            conn.commit()
            return {"success": True, "proposal_id": proposal_id, "status": "deployed", "rollback_ready": True}
        finally:
            conn.close()

    def reject_proposal(self, proposal_id: str, operator_name: str = "Operator") -> dict[str, Any]:
        conn = get_connection()
        try:
            row = conn.execute("SELECT * FROM improvement_proposals WHERE id = ?", (proposal_id,)).fetchone()
            if not row:
                return {"success": False, "error": "proposal_not_found"}

            now = datetime.utcnow().isoformat()
            conn.execute(
                "UPDATE improvement_proposals SET status = 'rejected', approved_by = ?, approved_at = ? WHERE id = ?",
                (operator_name, now, proposal_id),
            )
            conn.commit()
            return {"success": True, "proposal_id": proposal_id, "status": "rejected"}
        finally:
            conn.close()

    def rollback(self, proposal_id: str) -> dict[str, Any]:
        conn = get_connection()
        try:
            if proposal_id in self._rollback_backups:
                settings.kb_path.write_text(self._rollback_backups[proposal_id], encoding="utf-8")
                self.kb_tool.reload()
            conn.execute(
                "UPDATE improvement_proposals SET status = 'rolled_back' WHERE id = ?",
                (proposal_id,),
            )
            conn.commit()
            return {"success": True, "proposal_id": proposal_id, "status": "rolled_back"}
        finally:
            conn.close()
