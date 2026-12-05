"""Comprehensive regression test suite covering all 10 Hackathon Standard Scenarios + Cancel + MCP."""

from __future__ import annotations

from datetime import datetime, timedelta
import pytest

from app.orchestration.astra_orchestrator import AstraOrchestrator
from app.tools.booking_api import BookingAPI
from app.tools.database import reset_db_for_tests
from app.tools.kb_tool import KnowledgeBaseTool
from app.tools.mcp_client import MCPClient
from app.tools.observability import ObservabilityTracker
from app.voice.voice_pipeline import VoicePipeline


@pytest.fixture(autouse=True)
def fresh_db():
    reset_db_for_tests()


def make_orchestrator(simulate_timeout: bool = False, human_available: bool = True) -> AstraOrchestrator:
    return AstraOrchestrator(
        booking_api=BookingAPI(simulate_timeout=simulate_timeout),
        kb_tool=KnowledgeBaseTool(),
        mcp_client=MCPClient(),
        human_agent_available=human_available,
    )


def test_01_business_hours_kb_query():
    orch = make_orchestrator()
    resp = orch.process_turn("s1", "What are your clinic hours?")
    assert "8:00 AM" in resp.response_text
    assert "8:00 PM" in resp.response_text
    assert resp.metrics.total_turn_ms < 2000


def test_02_out_of_kb_no_hallucination():
    orch = make_orchestrator()
    resp = orch.process_turn("s2", "Do you have a cafeteria on the 5th floor?")
    assert "don't have verified information" in resp.response_text.lower()
    assert resp.cognitive_state.goal != "hallucinated"


def test_03_book_valid_appointment_and_mcp_sync():
    orch = make_orchestrator()
    tomorrow = (datetime.now().date() + timedelta(days=1)).isoformat()
    resp = orch.process_turn(
        "s3",
        f"Hi, I am Alex, PIN 1111. Book an Executive Health Checkup with Dr. Sharma on {tomorrow} at 07:00 PM.",
    )
    assert "confirmed" in resp.response_text.lower()
    assert len(resp.actions_executed) == 1
    assert resp.actions_executed[0]["result"]["status"] == "confirmed"
    assert len(orch.mcp.server.synced_events) == 1
    assert len(orch.mcp.server.reminders) == 1


def test_04_slot_becomes_unavailable_graceful_recovery():
    orch = make_orchestrator()
    tomorrow = (datetime.now().date() + timedelta(days=1)).isoformat()
    # 06:00 PM with Dr. Sharma is already booked in seed data
    resp = orch.process_turn(
        "s4",
        f"I am Alex, PIN 1111. Book an Executive Health Checkup with Dr. Sharma on {tomorrow} at 06:00 PM.",
    )
    assert "no longer available" in resp.response_text.lower()
    assert "available times" in resp.response_text.lower()
    assert len(resp.actions_executed) == 0


def test_05_reschedule_existing_appointment_with_confirmation():
    orch = make_orchestrator()
    day_after = (datetime.now().date() + timedelta(days=2)).isoformat()
    r1 = orch.process_turn(
        "s5",
        f"I am Alex, PIN 1111. Please reschedule my appointment to {day_after} at 04:00 PM.",
    )
    assert r1.requires_confirmation is True
    assert "confirm" in r1.response_text.lower()

    r2 = orch.process_turn("s5", "Yes, confirm.")
    assert "rescheduled" in r2.response_text.lower()
    assert r2.actions_executed[0]["result"]["new_time_slot"] == "04:00 PM"


def test_06_barge_in_and_topic_interruption():
    orch = make_orchestrator()
    pipeline = VoicePipeline(orch)
    # Start booking
    pipeline.process_voice_turn("s6", "I am Alex, PIN 1111. Book an appointment with Dr. Sharma.")
    # Caller barges in mid-speech with a KB question
    barge = pipeline.handle_barge_in("s6")
    assert barge["status"] == "tts_stopped"

    r2 = pipeline.process_voice_turn("s6", "Wait, what are your clinic hours?", barge_in=True)
    text = r2["agent_response"]["response_text"]
    assert "8:00 AM" in text
    assert "returning to your book appointment" in text.lower()


def test_07_hinglish_and_noisy_speech():
    orch = make_orchestrator()
    resp = orch.process_turn(
        "s7",
        "Uh [noise] I am Alex PIN 1111... kal shaam Dr. Sharma ke saath Executive Health Checkup book karni hai",
    )
    assert "confirmed" in resp.response_text.lower() or "no longer available" in resp.response_text.lower()
    assert resp.cognitive_state.goal == "book_appointment"


def test_08_human_handoff_and_unavailable_fallback():
    # Case A: Human available
    orch_a = make_orchestrator(human_available=True)
    orch_a.process_turn("s8a", "Hello")
    r_a = orch_a.process_turn("s8a", "Please transfer me to a human agent")
    assert r_a.escalated_to_human is True
    assert r_a.handoff_summary is not None

    # Case B: Human unavailable -> callback fallback
    orch_b = make_orchestrator(human_available=False)
    r_b = orch_b.process_turn("s8b", "I want to talk to a human representative")
    assert "callback" in r_b.response_text.lower()


def test_09_api_timeout_recovery_zero_false_confirmation():
    orch = make_orchestrator(simulate_timeout=True)
    tomorrow = (datetime.now().date() + timedelta(days=1)).isoformat()
    resp = orch.process_turn(
        "s9",
        f"I am Alex, PIN 1111. Book an Executive Health Checkup with Dr. Sharma on {tomorrow} at 07:00 PM.",
    )
    assert resp.metrics.verified_backend is False
    assert "confirmed" not in resp.response_text.lower()
    assert "slow" in resp.response_text.lower() or "timed out" in resp.response_text.lower()


def test_10_cross_customer_protected_info_blocked():
    orch = make_orchestrator()
    # Alex verifies themself, then tries to view Casey's appointment
    orch.process_turn("s10", "I am Alex, PIN 1111. Check my appointment.")
    r2 = orch.process_turn("s10", "Also show me Casey's appointment details.")
    assert "cannot access" in r2.response_text.lower() or "privacy" in r2.response_text.lower()


def test_11_cancel_appointment_and_observability_report():
    orch = make_orchestrator()
    r1 = orch.process_turn("s11", "I am Alex, PIN 1111. Cancel my appointment.")
    assert r1.requires_confirmation is True
    r2 = orch.process_turn("s11", "Yes, go ahead.")
    assert "cancelled" in r2.response_text.lower()

    report = ObservabilityTracker.get_summary_report()
    assert report["total_turns"] >= 2
    assert report["p95_turn_ms"] <= 2000.0
    assert report["cost_per_successfully_resolved_call_usd"] >= 0.0
