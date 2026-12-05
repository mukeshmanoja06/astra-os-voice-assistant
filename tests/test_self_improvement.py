"""Tests for the Signature Innovation Track: Self-Improving Voice Agent."""

from __future__ import annotations

import json
import pytest

from app.agents.self_improver import SelfImprovingAgent
from app.config import settings
from app.orchestration.astra_orchestrator import AstraOrchestrator
from app.tools.database import reset_db_for_tests
from app.tools.kb_tool import KnowledgeBaseTool


@pytest.fixture(autouse=True)
def fresh_db_and_kb():
    reset_db_for_tests()
    original_kb = settings.kb_path.read_text(encoding="utf-8")
    yield
    settings.kb_path.write_text(original_kb, encoding="utf-8")


def test_self_improving_loop_requires_operator_approval_and_supports_rollback():
    kb = KnowledgeBaseTool()
    orch = AstraOrchestrator(kb_tool=kb)
    improver = SelfImprovingAgent(kb_tool=kb)

    # 1. Trigger an out-of-KB question
    r1 = orch.process_turn("si_1", "Do you accept Star Health insurance?")
    assert "don't have verified information" in r1.response_text.lower()

    # 2. Analyze failures -> generates pending proposal (NOT auto-deployed!)
    proposals = improver.analyze_and_propose()
    assert len(proposals) == 1
    prop_id = proposals[0]["id"]
    assert proposals[0]["status"] == "pending_approval"
    assert proposals[0]["regression_test"]["validated_draft"] is True

    # Verify production KB was NOT silently modified
    assert kb.query("Do you accept Star Health insurance?")["found"] is False

    # 3. Operator approves with verified answer
    dep = improver.approve_and_deploy(
        prop_id,
        operator_name="Demo Operator",
        custom_answer="Yes, we accept Star Health, HDFC Ergo, and ICICI Lombard cashless insurance.",
    )
    assert dep["success"] is True
    assert dep["status"] == "deployed"

    # 4. Now the agent answers accurately from KB
    r2 = orch.process_turn("si_2", "Do you accept Star Health insurance?")
    assert "star health" in r2.response_text.lower()

    # 5. Rollback restores original KB
    rb = improver.rollback(prop_id)
    assert rb["status"] == "rolled_back"
    assert kb.query("Do you accept Star Health insurance?")["found"] is False
