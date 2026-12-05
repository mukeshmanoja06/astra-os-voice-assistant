"""ASTRA OS Master Orchestrator — executes the full Adaptive Thinking Loop."""

from __future__ import annotations

import time
import uuid
from typing import Any

from app.agents.booking_agent import BookingAgent
from app.agents.conversation_agent import ConversationAgent
from app.agents.escalation_agent import EscalationAgent
from app.agents.memory_agent import MemoryAgent
from app.agents.planner_agent import PlannerAgent
from app.agents.reflection_agent import ReflectionAgent
from app.agents.safety_agent import SafetyAgent
from app.agents.supervisor_agent import SupervisorAgent
from app.cognitive_engine.ambiguity_detector import AmbiguityDetector
from app.cognitive_engine.confidence_engine import ConfidenceEngine
from app.cognitive_engine.frustration_detector import FrustrationDetector
from app.cognitive_engine.goal_tracker import GoalTracker
from app.cognitive_engine.interruption_manager import InterruptionManager
from app.cognitive_engine.next_best_action import NextBestActionEngine
from app.memory.memory_manager import MemoryManager
from app.schemas import AgentResponse, TurnMetrics
from app.tools.booking_api import BookingAPI
from app.tools.kb_tool import KnowledgeBaseTool
from app.tools.mcp_client import MCPClient
from app.tools.observability import ObservabilityTracker
from app.orchestration.llm_router import LLMRouter


class AstraOrchestrator:
    def __init__(
        self,
        booking_api: BookingAPI | None = None,
        kb_tool: KnowledgeBaseTool | None = None,
        mcp_client: MCPClient | None = None,
        human_agent_available: bool = True,
    ) -> None:
        self.api = booking_api or BookingAPI()
        self.kb = kb_tool or KnowledgeBaseTool()
        self.mcp = mcp_client or MCPClient()
        self.memory = MemoryManager()

        self.supervisor = SupervisorAgent()
        self.conversation = ConversationAgent()
        self.planner = PlannerAgent()
        self.booking_agent = BookingAgent(self.api, self.mcp)
        self.memory_agent = MemoryAgent(self.memory)
        self.safety = SafetyAgent()
        self.reflection_agent = ReflectionAgent()
        self.escalation = EscalationAgent(human_agent_available=human_agent_available)

        self.goal_tracker = GoalTracker()
        self.ambiguity = AmbiguityDetector()
        self.interruption = InterruptionManager()
        self.frustration = FrustrationDetector()

    def process_turn(
        self,
        session_id: str,
        user_text: str,
        barge_in: bool = False,
        stt_ms: float = 0.0,
    ) -> AgentResponse:
        t0 = time.perf_counter()
        session = self.memory.get_session(session_id)

        if barge_in:
            session.barge_in_count += 1
            session.speaking_active = False

        session.add_turn("user", user_text)

        # 1. Emotional Adaptation
        emo = self.frustration.analyze(user_text, session.barge_in_count)
        state = session.cognitive_state
        state.frustration_score = emo["frustration_level"]
        state.engagement_level = emo["engagement_level"]
        state.urgency_level = emo["urgency_level"]

        # 2. Cross-Customer Privacy & Safety Check
        privacy_check = self.safety.check_cross_customer_access(session, user_text)
        if not privacy_check["allowed"]:
            return self._finalize_response(
                session=session,
                t0=t0,
                stt_ms=stt_ms,
                intent="privacy_blocked",
                model_tier="deterministic",
                response_text=privacy_check["message"],
                barge_in=barge_in,
                verified_backend=True,
                failure_reason="unauthorized_cross_customer_access",
            )

        # 3. Intent & Slot Detection
        parsed = self.supervisor.detect_intent_and_slots(user_text, current_goal=state.goal)
        intent = parsed["intent"]
        confidence = parsed["confidence"]
        extracted = parsed["extracted_slots"]

        # Merge extracted slots into working memory
        for k, v in extracted.items():
            if k == "identifier":
                session.pending_verification_identifier = v
            elif k in ("date", "time_slot") and (state.goal == "reschedule_appointment" or intent == "reschedule_appointment"):
                session.slots[f"new_{k}"] = v
            else:
                session.slots[k] = v

        # Handle identity verification if identifier + pin are available
        if not session.verified_customer_id and (session.pending_verification_identifier or extracted.get("pin")):
            ident = session.pending_verification_identifier
            pin = extracted.get("pin") or session.slots.get("pin")
            if ident and pin:
                try:
                    ver = self.api.verify_caller(ident, pin)
                    if ver.get("verified"):
                        session.verified_customer_id = ver["customer_id"]
                        session.verified_customer_name = ver["name"]
                        self.memory.load_customer_context(session, ver["customer_id"], ver["name"])
                        # Pre-fill preferred time if user didn't specify
                        prefs = state.user_preferences
                        if not session.slots.get("time_slot") and prefs.get("preferred_time") == "evening":
                            session.slots.setdefault("preferred_time_hint", "06:00 PM")
                    else:
                        return self._finalize_response(
                            session=session,
                            t0=t0,
                            stt_ms=stt_ms,
                            intent=intent,
                            model_tier="deterministic",
                            response_text="I couldn't verify that PIN. Could you please double-check your name or phone number and 4-digit PIN?",
                            barge_in=barge_in,
                            verified_backend=True,
                            requires_verification=True,
                        )
                except Exception:
                    return self._finalize_response(
                        session=session,
                        t0=t0,
                        stt_ms=stt_ms,
                        intent=intent,
                        model_tier="deterministic",
                        response_text="Our verification service is momentarily slow. I can still answer general questions or connect you to a human specialist.",
                        barge_in=barge_in,
                        verified_backend=False,
                        failure_reason="api_timeout",
                    )

        # 4. Handle Pending Confirmation for Destructive Actions (Cancel / Reschedule)
        if session.pending_confirmation_action:
            decision = self.safety.is_confirmation_utterance(user_text)
            if decision is True:
                pending = session.pending_confirmation_action
                session.pending_confirmation_action = None
                return self._execute_confirmed_action(session, pending, t0, stt_ms, barge_in)
            elif decision is False:
                session.pending_confirmation_action = None
                state.goal_completion_percentage = 100
                state.task_status = "cancelled_by_user"
                return self._finalize_response(
                    session=session,
                    t0=t0,
                    stt_ms=stt_ms,
                    intent=state.goal,
                    model_tier="deterministic",
                    response_text="No problem, I have not made any changes to your appointment. How else can I help?",
                    barge_in=barge_in,
                    verified_backend=True,
                )

        # 5. Interruption / Topic Shift Detection
        if state.goal and state.task_status == "in_progress" and intent in ("kb_query", "human_handoff") and intent != state.goal:
            self.interruption.save_current_goal(session)

        active_goal = intent if intent != "unknown" else (state.goal or "kb_query")
        state.confidence_score = confidence
        state.risk_level = self.safety.evaluate_risk(active_goal)

        # 6. Route by Intent / Goal
        if active_goal == "greeting":
            return self._finalize_response(
                session=session,
                t0=t0,
                stt_ms=stt_ms,
                intent="greeting",
                model_tier="deterministic",
                response_text="Hello! I'm ASTRA, your voice assistant at Astra Health Clinic. How can I help you today?",
                barge_in=barge_in,
                verified_backend=True,
            )

        if active_goal == "human_handoff":
            esc = self.escalation.escalate(session, reason="Caller requested human agent")
            ObservabilityTracker.record_call_transcript(
                session_id=session_id,
                customer_id=session.verified_customer_id,
                turns=session.turns,
                outcome="escalated",
                escalated=True,
                failure_reason="human_requested",
            )
            return self._finalize_response(
                session=session,
                t0=t0,
                stt_ms=stt_ms,
                intent="human_handoff",
                model_tier="fast",
                response_text=esc["message"],
                barge_in=barge_in,
                verified_backend=True,
                escalated=True,
                handoff_summary=esc["summary"],
            )

        if active_goal == "kb_query":
            kb_res = self.kb.query(user_text)
            if kb_res["found"]:
                reply = kb_res["answer"]
                if self.interruption.has_pending_goal(session):
                    prev = self.interruption.pop_previous_goal(session)
                    if prev:
                        state.goal = prev.previous_goal
                        session.slots = prev.slots_collected
                        next_q = self.ambiguity.highest_value_question(prev.pending_information)
                        if next_q:
                            reply = f"{reply} Returning to your {prev.previous_goal.replace('_', ' ')}: {next_q}"
                return self._finalize_response(
                    session=session,
                    t0=t0,
                    stt_ms=stt_ms,
                    intent="kb_query",
                    model_tier="deterministic",
                    response_text=reply,
                    barge_in=barge_in,
                    verified_backend=True,
                )
            else:
                # Never hallucinate! Record gap for Self-Improving Agent
                ObservabilityTracker.record_call_transcript(
                    session_id=session_id,
                    customer_id=session.verified_customer_id,
                    turns=session.turns,
                    outcome="unresolved_kb_gap",
                    escalated=False,
                    failure_reason="kb_missing_topic",
                )
                return self._finalize_response(
                    session=session,
                    t0=t0,
                    stt_ms=stt_ms,
                    intent="kb_query",
                    model_tier="fast",
                    response_text="I don't have verified information on that in our clinic knowledge base, and I don't want to guess. Would you like me to connect you with a human specialist?",
                    barge_in=barge_in,
                    verified_backend=True,
                )

        if active_goal == "view_appointments":
            if not session.verified_customer_id:
                return self._finalize_response(
                    session=session,
                    t0=t0,
                    stt_ms=stt_ms,
                    intent="view_appointments",
                    model_tier="deterministic",
                    response_text="To view your appointments, please share your name or phone number along with your 4-digit PIN.",
                    barge_in=barge_in,
                    verified_backend=True,
                    requires_verification=True,
                )
            try:
                apts = self.api.get_customer_appointments(session.verified_customer_id)
                if not apts:
                    msg = f"You have no upcoming confirmed appointments, {session.verified_customer_name}."
                else:
                    first = apts[0]
                    msg = f"You have {len(apts)} upcoming appointment: {first['appointment_type']} with {first['provider_name']} on {first['date']} at {first['time_slot']}."
                return self._finalize_response(
                    session=session,
                    t0=t0,
                    stt_ms=stt_ms,
                    intent="view_appointments",
                    model_tier="deterministic",
                    response_text=msg,
                    barge_in=barge_in,
                    verified_backend=True,
                )
            except Exception:
                return self._finalize_response(
                    session=session,
                    t0=t0,
                    stt_ms=stt_ms,
                    intent="view_appointments",
                    model_tier="fast",
                    response_text="I'm unable to reach the appointment system right now due to a timeout. Please try again in a moment or ask for a human agent.",
                    barge_in=barge_in,
                    verified_backend=False,
                    failure_reason="api_timeout",
                )

        # 7. Workflow Execution: Book / Reschedule / Cancel
        if active_goal in ("book_appointment", "reschedule_appointment", "cancel_appointment"):
            # Auto-select appointment_id if user is verified and has 1 appointment for reschedule/cancel
            if active_goal in ("reschedule_appointment", "cancel_appointment") and session.verified_customer_id and not session.slots.get("appointment_id"):
                try:
                    apts = self.api.get_customer_appointments(session.verified_customer_id)
                    if len(apts) >= 1:
                        session.slots["appointment_id"] = apts[0]["id"]
                except Exception:
                    return self._finalize_response(
                        session=session,
                        t0=t0,
                        stt_ms=stt_ms,
                        intent=active_goal,
                        model_tier="fast",
                        response_text="Our appointment backend timed out while fetching your booking. I have not made any changes. Would you like me to connect you to a human agent?",
                        barge_in=barge_in,
                        verified_backend=False,
                        failure_reason="api_timeout",
                    )

            missing = self.ambiguity.detect_missing(
                goal=active_goal,
                slots=session.slots,
                is_verified=bool(session.verified_customer_id),
                has_identifier=bool(session.pending_verification_identifier),
            )
            self.goal_tracker.update(state, active_goal, session.slots, missing, task_completed=False)
            state.next_best_action = NextBestActionEngine.compute(active_goal, missing, False, False)

            if missing:
                q = self.ambiguity.highest_value_question(missing)
                tier = LLMRouter.select_tier(active_goal, len(missing), state.frustration_score)
                return self._finalize_response(
                    session=session,
                    t0=t0,
                    stt_ms=stt_ms,
                    intent=active_goal,
                    model_tier=tier,
                    response_text=q or "Could you please provide more details?",
                    barge_in=barge_in,
                    verified_backend=True,
                    requires_verification=("identity" in missing or "pin" in missing),
                )

            # All slots gathered!
            if active_goal in ("reschedule_appointment", "cancel_appointment"):
                # Require explicit confirmation for destructive changes
                session.pending_confirmation_action = {
                    "goal": active_goal,
                    "slots": dict(session.slots),
                }
                if active_goal == "cancel_appointment":
                    confirm_msg = f"Just to confirm, would you like me to cancel appointment {session.slots['appointment_id']}?"
                else:
                    confirm_msg = (
                        f"Just to confirm, should I reschedule appointment {session.slots['appointment_id']} "
                        f"to {session.slots['new_date']} at {session.slots['new_time_slot']}?"
                    )
                state.next_best_action = NextBestActionEngine.compute(active_goal, [], True, False)
                return self._finalize_response(
                    session=session,
                    t0=t0,
                    stt_ms=stt_ms,
                    intent=active_goal,
                    model_tier="fast",
                    response_text=confirm_msg,
                    barge_in=barge_in,
                    verified_backend=True,
                    requires_confirmation=True,
                )

            # Book appointment directly (after ConfidenceEngine check)
            if ConfidenceEngine.decide(confidence) == "clarify":
                return self._finalize_response(
                    session=session,
                    t0=t0,
                    stt_ms=stt_ms,
                    intent=active_goal,
                    model_tier="fast",
                    response_text="Just to be sure, could you confirm you'd like to book this appointment?",
                    barge_in=barge_in,
                    verified_backend=True,
                )

            return self._execute_booking_now(session, t0, stt_ms, barge_in)

        # Fallback for unknown intent — never hallucinate
        return self._finalize_response(
            session=session,
            t0=t0,
            stt_ms=stt_ms,
            intent="unknown",
            model_tier="fast",
            response_text="I didn't quite catch that. I can help you book, reschedule, or cancel an appointment, or answer questions about clinic hours and doctors.",
            barge_in=barge_in,
            verified_backend=True,
        )

    def _execute_booking_now(self, session: Any, t0: float, stt_ms: float, barge_in: bool) -> AgentResponse:
        cal_pref = session.cognitive_state.user_preferences.get("calendar", "Google Calendar")
        res = self.booking_agent.execute_booking(
            customer_id=session.verified_customer_id,
            customer_name=session.verified_customer_name or "Customer",
            slots=session.slots,
            calendar_provider=cal_pref,
        )
        if res.success:
            d = res.data
            self.goal_tracker.update(session.cognitive_state, "book_appointment", session.slots, [], task_completed=True)
            session.cognitive_state.next_best_action = "Offer calendar sync confirmation"
            ObservabilityTracker.record_call_transcript(
                session_id=session.session_id,
                customer_id=session.verified_customer_id,
                turns=session.turns,
                outcome="resolved",
            )
            msg = (
                f"Your {d['appointment_type']} with {d['provider']} is confirmed for "
                f"{d['date']} at {d['time_slot']} at {d['location']}. Reference ID is {d['appointment_id']}."
            )
            return self._finalize_response(
                session=session,
                t0=t0,
                stt_ms=stt_ms,
                intent="book_appointment",
                model_tier="fast",
                response_text=msg,
                barge_in=barge_in,
                verified_backend=True,
                actions_executed=[{"tool": "booking_api.book_appointment", "result": d}],
                proactive_offer=f"I've also synced this to your {cal_pref} and scheduled a reminder.",
            )

        # Handle slot conflict or timeout gracefully — ZERO false confirmations!
        if res.data.get("error") == "slot_unavailable":
            alts = res.data.get("alternatives", [])
            alt_text = ", ".join(alts[:3]) if alts else "no other slots today"
            session.slots.pop("time_slot", None)
            return self._finalize_response(
                session=session,
                t0=t0,
                stt_ms=stt_ms,
                intent="book_appointment",
                model_tier="fast",
                response_text=f"That slot is no longer available. Available times on {session.slots.get('date')} are: {alt_text}. Which one would you like?",
                barge_in=barge_in,
                verified_backend=True,
                failure_reason="slot_unavailable",
            )

        # Timeout or backend error
        ObservabilityTracker.record_call_transcript(
            session_id=session.session_id,
            customer_id=session.verified_customer_id,
            turns=session.turns,
            outcome="failed_backend_timeout",
            failure_reason="api_timeout",
        )
        return self._finalize_response(
            session=session,
            t0=t0,
            stt_ms=stt_ms,
            intent="book_appointment",
            model_tier="fast",
            response_text="I'm sorry, our booking system timed out before confirming your slot, so your appointment has NOT been booked yet. Would you like me to retry or connect you to a human agent?",
            barge_in=barge_in,
            verified_backend=False,
            failure_reason="api_timeout",
        )

    def _execute_confirmed_action(
        self,
        session: Any,
        pending: dict[str, Any],
        t0: float,
        stt_ms: float,
        barge_in: bool,
    ) -> AgentResponse:
        goal = pending["goal"]
        slots = pending["slots"]

        if goal == "reschedule_appointment":
            res = self.booking_agent.execute_reschedule(
                customer_id=session.verified_customer_id,
                appointment_id=slots["appointment_id"],
                new_date=slots["new_date"],
                new_time_slot=slots["new_time_slot"],
            )
            if res.success:
                self.goal_tracker.update(session.cognitive_state, goal, slots, [], task_completed=True)
                ObservabilityTracker.record_call_transcript(
                    session_id=session.session_id,
                    customer_id=session.verified_customer_id,
                    turns=session.turns,
                    outcome="resolved",
                )
                return self._finalize_response(
                    session=session,
                    t0=t0,
                    stt_ms=stt_ms,
                    intent=goal,
                    model_tier="fast",
                    response_text=f"Done! Your appointment {slots['appointment_id']} has been rescheduled to {res.data['new_date']} at {res.data['new_time_slot']}.",
                    barge_in=barge_in,
                    verified_backend=True,
                    actions_executed=[{"tool": "booking_api.reschedule_appointment", "result": res.data}],
                )
            return self._finalize_response(
                session=session,
                t0=t0,
                stt_ms=stt_ms,
                intent=goal,
                model_tier="fast",
                response_text="I couldn't complete the reschedule because the backend timed out or the slot became unavailable. Your original appointment remains unchanged.",
                barge_in=barge_in,
                verified_backend=False,
                failure_reason=res.data.get("error", "reschedule_failed"),
            )

        if goal == "cancel_appointment":
            res = self.booking_agent.execute_cancel(
                customer_id=session.verified_customer_id,
                appointment_id=slots["appointment_id"],
            )
            if res.success:
                self.goal_tracker.update(session.cognitive_state, goal, slots, [], task_completed=True)
                ObservabilityTracker.record_call_transcript(
                    session_id=session.session_id,
                    customer_id=session.verified_customer_id,
                    turns=session.turns,
                    outcome="resolved",
                )
                return self._finalize_response(
                    session=session,
                    t0=t0,
                    stt_ms=stt_ms,
                    intent=goal,
                    model_tier="fast",
                    response_text=f"Your appointment {slots['appointment_id']} has been cancelled.",
                    barge_in=barge_in,
                    verified_backend=True,
                    actions_executed=[{"tool": "booking_api.cancel_appointment", "result": res.data}],
                )
            return self._finalize_response(
                session=session,
                t0=t0,
                stt_ms=stt_ms,
                intent=goal,
                model_tier="fast",
                response_text="I couldn't cancel your appointment right now due to a system error. Please try again or ask for a human agent.",
                barge_in=barge_in,
                verified_backend=False,
                failure_reason=res.data.get("error", "cancel_failed"),
            )

        return self._finalize_response(
            session=session,
            t0=t0,
            stt_ms=stt_ms,
            intent=goal,
            model_tier="fast",
            response_text="Action completed.",
            barge_in=barge_in,
            verified_backend=True,
        )

    def _finalize_response(
        self,
        session: Any,
        t0: float,
        stt_ms: float,
        intent: str,
        model_tier: str,
        response_text: str,
        barge_in: bool,
        verified_backend: bool,
        actions_executed: list[dict[str, Any]] | None = None,
        requires_confirmation: bool = False,
        requires_verification: bool = False,
        escalated: bool = False,
        handoff_summary: str | None = None,
        proactive_offer: str | None = None,
        failure_reason: str | None = None,
    ) -> AgentResponse:
        emo_style = "short_empathetic" if session.cognitive_state.frustration_score >= 0.5 else "natural"
        final_text = self.conversation.format_voice_response(
            response_text,
            style=emo_style,
            proactive_offer=proactive_offer,
        )
        session.add_turn("assistant", final_text)

        last_user = next((t["text"] for t in reversed(session.turns) if t["role"] == "user"), "")
        graph_snap = self.memory_agent.update_from_turn(session, last_user)

        reflection = self.reflection_agent.reflect(
            state=session.cognitive_state,
            verified_backend=verified_backend,
            escalated=escalated,
        )

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0 + stt_ms, 2)
        in_tokens = max(10, len(last_user.split()) * 2)
        out_tokens = max(10, len(final_text.split()) * 2)
        cost = ObservabilityTracker.estimate_cost(
            model_tier=model_tier,
            input_tokens=in_tokens,
            output_tokens=out_tokens,
            stt_seconds=max(1.0, len(last_user.split()) * 0.4),
            tts_chars=len(final_text),
        )

        metrics = TurnMetrics(
            turn_id=f"turn_{uuid.uuid4().hex[:8]}",
            session_id=session.session_id,
            intent=intent,
            model_tier=model_tier,  # type: ignore[arg-type]
            stt_ms=stt_ms,
            llm_ms=round(elapsed_ms * 0.4, 2),
            tool_ms=round(elapsed_ms * 0.4, 2),
            tts_first_audio_ms=12.0,
            total_turn_ms=elapsed_ms,
            input_tokens=in_tokens,
            output_tokens=out_tokens,
            tts_chars=len(final_text),
            estimated_cost_usd=cost,
            barge_in_detected=barge_in,
            verified_backend=verified_backend,
            escalated=escalated,
        )
        ObservabilityTracker.record_turn(metrics)

        return AgentResponse(
            session_id=session.session_id,
            response_text=final_text,
            cognitive_state=session.cognitive_state,
            reflection=reflection,
            actions_executed=actions_executed or [],
            requires_confirmation=requires_confirmation,
            requires_verification=requires_verification,
            escalated_to_human=escalated,
            handoff_summary=handoff_summary,
            metrics=metrics,
            proactive_offer=proactive_offer,
            memory_graph_snapshot=graph_snap,
        )
