"""Real-Time Voice Pipeline coordinating STT, Orchestrator, TTS, and Barge-In."""

from __future__ import annotations

from typing import Any

from app.orchestration.astra_orchestrator import AstraOrchestrator
from app.voice.stt_adapter import STTAdapter
from app.voice.tts_adapter import TTSAdapter


class VoicePipeline:
    def __init__(self, orchestrator: AstraOrchestrator) -> None:
        self.orchestrator = orchestrator
        self.stt = STTAdapter()
        self.tts = TTSAdapter()

    def handle_barge_in(self, session_id: str) -> dict[str, Any]:
        self.tts.cancel()
        session = self.orchestrator.memory.get_session(session_id)
        session.speaking_active = False
        session.barge_in_count += 1
        return {"status": "tts_stopped", "session_id": session_id, "barge_in_count": session.barge_in_count}

    def process_voice_turn(self, session_id: str, transcript: str, barge_in: bool = False) -> dict[str, Any]:
        if barge_in:
            self.tts.cancel()

        stt_out = self.stt.transcribe_text_frame(transcript)
        resp = self.orchestrator.process_turn(
            session_id=session_id,
            user_text=stt_out["transcript"],
            barge_in=barge_in,
            stt_ms=stt_out["stt_ms"],
        )
        chunks = list(self.tts.stream_chunks(resp.response_text))
        return {
            "agent_response": resp.model_dump(),
            "tts_chunks": chunks,
        }
