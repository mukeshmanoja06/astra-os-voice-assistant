# ASTRA OS — Architecture, Latency & Cost Optimization

## 1. Modular 6-Layer Architecture
1. **Caller Interface & Audio (`app/web/index.html`, `app/main.py`)**: Frosted-glass ASTRA OS console with sidebar navigation (`Dashboard`, `Live Voice & Chat`, `Memory Graph`, `Settings`, `About`), holographic Cognitive State & Memory Graph visualizations, Browser Web Speech API + authenticated WebSocket streaming (`/ws/voice/{session_id}`) with instant barge-in cancellation.
2. **Authentication & RBAC (`app/auth.py`, `app/tools/database.py`)**: PBKDF2-HMAC-SHA256 password hashing, HS256 signed JWT Bearer/cookie authentication with server-side token revocation (`/api/auth/login`, `/api/auth/register`, `/api/auth/logout`, `/api/auth/me`), session ownership enforcement, and Role-Based Access Control (`admin`, `operator`, `customer`).
2. **Speech Input (`app/voice/stt_adapter.py`)**: Pluggable STT adapter (Web Speech / Deepgram) with Hinglish & filler-noise normalization.
3. **Cognitive Engine & Multi-Agent Orchestration (`app/cognitive_engine/`, `app/agents/`, `app/orchestration/`)**:
   - **Supervisor, Planner, Conversation, Booking, Memory, Safety, Reflection, Analytics, Escalation** agents.
   - **8 Cognitive Modules**: Goal Tracker, Confidence Engine (`>90%` execute, `60-90%` verify, `<60%` clarify), Ambiguity Detector (asks only the single highest-value missing question), Interruption Manager (saves/resumes goal across barge-ins), Next Best Action, Frustration Detector, Reflection Engine, and Dynamic Memory Graph.
4. **Knowledge & Tool Execution (`app/tools/`)**:
   - Grounded Knowledge Base (`kb_tool.py`) with strict `found=False` fallback (zero hallucination).
   - Deterministic SQLite Booking API (`booking_api.py`) using `BEGIN IMMEDIATE` atomic slot locking (zero double-booking, zero false confirmations).
   - **Model Context Protocol (MCP)** JSON-RPC 2.0 server/client (`mcp_server.py`, `mcp_client.py`) for `calendar.sync_event`, `notifications.send_reminder`, and `crm.log_interaction`.
5. **Speech Output (`app/voice/tts_adapter.py`)**: Sentence-chunked streaming TTS with immediate `cancel()` on barge-in.
6. **Observability & Self-Improvement (`app/tools/observability.py`, `app/agents/self_improver.py`)**: Tracks P50/P95 latency, Cost per Successfully Resolved Call, and analyzes failed/escalated transcripts to propose KB patches + regression tests requiring human operator approval and supporting rollback.

## 2. Latency & Cost Optimizations
- **Tiered Model Routing (`llm_router.py`)**: Routes greetings, KB lookups, and verification turns through deterministic/fast paths (`0` LLM token cost, `<15 ms` latency), reserving strong models only for high-frustration or multi-ambiguity turns.
- **Working Memory Context Compression**: Caps active prompt context to the most recent 6–12 turns to keep input tokens minimal.
- **Sentence-Chunked TTS**: Streams the first phrase immediately rather than waiting for full-response synthesis.
