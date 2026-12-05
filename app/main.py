"""ASTRA OS FastAPI Application, Auth/RBAC & Real-Time Voice WebSocket Server."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Response, WebSocket, WebSocketDisconnect, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.agents.analytics_agent import AnalyticsAgent
from app.agents.self_improver import SelfImprovingAgent
from app.auth import (
    AuthenticatedUser,
    VALID_ROLES,
    authenticate_websocket,
    create_access_token,
    extract_raw_token,
    get_current_user,
    get_user_by_email,
    hash_password,
    require_roles,
    revoke_token,
    verify_password,
)
from app.config import settings
from app.orchestration.astra_orchestrator import AstraOrchestrator
from app.tools.booking_api import BookingAPI
from app.tools.database import get_connection, init_db
from app.tools.kb_tool import KnowledgeBaseTool
from app.tools.mcp_client import MCPClient
from app.voice.voice_pipeline import VoicePipeline


booking_api = BookingAPI()
kb_tool = KnowledgeBaseTool()
mcp_client = MCPClient()
orchestrator = AstraOrchestrator(booking_api=booking_api, kb_tool=kb_tool, mcp_client=mcp_client)
voice_pipeline = VoicePipeline(orchestrator)
self_improver = SelfImprovingAgent(kb_tool=kb_tool)

# Tracks session ownership to prevent cross-user session hijacking
_session_owners: dict[str, str] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="ASTRA OS — Voice Executive Assistant", version="1.0.0", lifespan=lifespan)

WEB_INDEX = Path(__file__).resolve().parent / "web" / "index.html"


class LoginRequest(BaseModel):
    email: str
    password: str


class RegisterRequest(BaseModel):
    email: str
    full_name: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=6, max_length=128)


class UpdateRoleRequest(BaseModel):
    role: str
    is_active: bool | None = None


class ChatRequest(BaseModel):
    session_id: str = "demo_session"
    text: str
    barge_in: bool = False


class ApproveProposalRequest(BaseModel):
    operator_name: str | None = None
    custom_answer: str | None = None


class FaultInjectionRequest(BaseModel):
    simulate_timeout: bool | None = None
    human_agent_available: bool | None = None


def _authorize_and_bind_session(session_id: str, user: AuthenticatedUser) -> None:
    """Enforce session ownership and bind customer identity when authenticated as a customer."""
    owner = _session_owners.get(session_id)
    if owner is None:
        _session_owners[session_id] = user.id
    elif owner != user.id and user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: You do not have access to this conversation session.",
        )

    if user.role == "customer" and user.customer_id:
        session = orchestrator.memory.get_session(session_id)
        if not session.verified_customer_id:
            session.verified_customer_id = user.customer_id
            session.verified_customer_name = user.full_name
            orchestrator.memory.load_customer_context(session, user.customer_id, user.full_name)


def _serialize_user(user_row: dict[str, Any]) -> dict[str, Any]:
    from app.auth import ROLE_PERMISSIONS

    role = user_row["role"]
    return {
        "id": user_row["id"],
        "email": user_row["email"],
        "full_name": user_row["full_name"],
        "role": role,
        "customer_id": user_row.get("customer_id"),
        "permissions": ROLE_PERMISSIONS.get(role, ROLE_PERMISSIONS["customer"]),
    }


@app.get("/", response_class=HTMLResponse)
async def serve_ui():
    if WEB_INDEX.exists():
        return HTMLResponse(WEB_INDEX.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>ASTRA OS</h1><p>UI file missing.</p>")


@app.get("/health")
async def health():
    return {"status": "ok", "service": "ASTRA OS"}


# ---------------------------------------------------------------------------
# Authentication & User Management Endpoints
# ---------------------------------------------------------------------------


@app.post("/api/auth/login")
async def login(req: LoginRequest, response: Response):
    init_db()
    user = get_user_by_email(req.email)
    if not user or not verify_password(req.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if not user["is_active"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled. Contact an administrator.",
        )

    token, _, exp = create_access_token(user)
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=settings.auth_token_ttl_minutes * 60,
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": exp,
        "user": _serialize_user(user),
    }


@app.post("/api/auth/register", status_code=status.HTTP_201_CREATED)
async def register(req: RegisterRequest, response: Response):
    init_db()
    email = req.email.strip().lower()
    if "@" not in email or "." not in email.split("@", 1)[-1]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Please enter a valid email address.")
    if get_user_by_email(email):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists.")

    user_id = f"usr_{uuid.uuid4().hex[:8]}"
    now_iso = datetime.utcnow().isoformat()
    password_hash = hash_password(req.password)

    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO users (id, email, full_name, password_hash, role, customer_id, is_active, created_at)
            VALUES (?, ?, ?, ?, 'customer', NULL, 1, ?)
            """,
            (user_id, email, req.full_name.strip(), password_hash, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    user = get_user_by_email(email)
    assert user is not None
    token, _, exp = create_access_token(user)
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=settings.auth_token_ttl_minutes * 60,
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": exp,
        "user": _serialize_user(user),
    }


@app.post("/api/auth/logout")
async def logout(response: Response, token: str | None = Depends(extract_raw_token)):
    if token:
        try:
            from app.auth import decode_access_token

            payload = decode_access_token(token)
            if payload.get("jti"):
                revoke_token(payload["jti"], int(payload.get("exp", 0)))
        except HTTPException:
            pass
    response.delete_cookie(key=settings.auth_cookie_name)
    return {"status": "logged_out"}


@app.get("/api/auth/me")
async def auth_me(user: AuthenticatedUser = Depends(get_current_user)):
    return {
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "role": user.role,
            "customer_id": user.customer_id,
            "permissions": user.permissions,
        }
    }


@app.get("/api/auth/users")
async def list_users(_: AuthenticatedUser = Depends(require_roles("admin"))):
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT id, email, full_name, role, customer_id, is_active, created_at FROM users ORDER BY created_at ASC"
        ).fetchall()
        return {"users": [dict(r) for r in rows]}
    finally:
        conn.close()


@app.patch("/api/auth/users/{user_id}/role")
async def update_user_role(
    user_id: str,
    body: UpdateRoleRequest,
    current_admin: AuthenticatedUser = Depends(require_roles("admin")),
):
    if body.role not in VALID_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid role '{body.role}'. Valid roles: {', '.join(VALID_ROLES)}.",
        )
    if user_id == current_admin.id and (body.role != "admin" or body.is_active is False):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot demote or deactivate their own active account.",
        )

    conn = get_connection()
    try:
        existing = conn.execute("SELECT id, is_active FROM users WHERE id = ?", (user_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
        next_active = existing["is_active"] if body.is_active is None else (1 if body.is_active else 0)
        conn.execute(
            "UPDATE users SET role = ?, is_active = ? WHERE id = ?",
            (body.role, next_active, user_id),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT id, email, full_name, role, customer_id, is_active, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        return {"user": dict(updated)}
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Protected Voice, Chat, Cognitive & Observability Endpoints
# ---------------------------------------------------------------------------


@app.post("/api/chat")
async def chat_turn(req: ChatRequest, user: AuthenticatedUser = Depends(get_current_user)):
    _authorize_and_bind_session(req.session_id, user)
    resp = orchestrator.process_turn(session_id=req.session_id, user_text=req.text, barge_in=req.barge_in)
    return resp.model_dump()


@app.websocket("/ws/voice/{session_id}")
async def voice_ws(websocket: WebSocket, session_id: str):
    user = await authenticate_websocket(websocket)
    if not user:
        await websocket.close(code=4401, reason="Authentication required")
        return

    try:
        _authorize_and_bind_session(session_id, user)
    except HTTPException:
        await websocket.close(code=4403, reason="Forbidden session access")
        return

    await websocket.accept()
    try:
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type", "utterance")
            if msg_type == "barge_in":
                res = voice_pipeline.handle_barge_in(session_id)
                await websocket.send_json({"type": "barge_in_ack", "data": res})
                continue

            transcript = data.get("text", "")
            barge_in = bool(data.get("barge_in", False))
            result = voice_pipeline.process_voice_turn(session_id, transcript, barge_in=barge_in)
            await websocket.send_json({"type": "tts_stream", "chunks": result["tts_chunks"]})
            await websocket.send_json({"type": "agent_state", "data": result["agent_response"]})
    except WebSocketDisconnect:
        pass


@app.get("/api/metrics")
async def get_metrics(_: AuthenticatedUser = Depends(get_current_user)):
    return AnalyticsAgent.get_report()


@app.get("/api/memory-graph")
async def get_memory_graph(entity: str | None = None, user: AuthenticatedUser = Depends(get_current_user)):
    if user.role == "customer":
        if entity and entity.strip().lower() != user.full_name.strip().lower():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden: Customers may only inspect their own memory graph.",
            )
        return orchestrator.memory.graph.snapshot(entity=user.full_name)
    return orchestrator.memory.graph.snapshot(entity=entity)


@app.get("/api/mcp/tools")
async def list_mcp_tools(_: AuthenticatedUser = Depends(get_current_user)):
    return {"tools": mcp_client.list_tools()}


@app.get("/api/self-improve/proposals")
async def list_proposals(_: AuthenticatedUser = Depends(get_current_user)):
    return {"proposals": self_improver.list_proposals()}


@app.post("/api/self-improve/analyze")
async def run_self_improve_analysis(_: AuthenticatedUser = Depends(require_roles("operator", "admin"))):
    proposals = self_improver.analyze_and_propose()
    return {"new_proposals": proposals, "all_proposals": self_improver.list_proposals()}


@app.post("/api/self-improve/approve/{proposal_id}")
async def approve_proposal(
    proposal_id: str,
    body: ApproveProposalRequest,
    user: AuthenticatedUser = Depends(require_roles("operator", "admin")),
):
    return self_improver.approve_and_deploy(
        proposal_id=proposal_id,
        operator_name=body.operator_name or user.full_name,
        custom_answer=body.custom_answer,
    )


@app.post("/api/self-improve/reject/{proposal_id}")
async def reject_proposal(
    proposal_id: str,
    user: AuthenticatedUser = Depends(require_roles("operator", "admin")),
):
    return self_improver.reject_proposal(proposal_id=proposal_id, operator_name=user.full_name)


@app.post("/api/self-improve/rollback/{proposal_id}")
async def rollback_proposal(
    proposal_id: str,
    _: AuthenticatedUser = Depends(require_roles("operator", "admin")),
):
    return self_improver.rollback(proposal_id)


@app.get("/api/admin/fault-injection")
async def get_fault_injection(_: AuthenticatedUser = Depends(require_roles("admin"))):
    return {
        "simulate_timeout": booking_api.simulate_timeout,
        "human_agent_available": orchestrator.escalation.human_agent_available,
    }


@app.post("/api/admin/fault-injection")
async def set_fault_injection(
    body: FaultInjectionRequest,
    _: AuthenticatedUser = Depends(require_roles("admin")),
):
    if body.simulate_timeout is not None:
        booking_api.simulate_timeout = body.simulate_timeout
    if body.human_agent_available is not None:
        orchestrator.escalation.human_agent_available = body.human_agent_available
    return {
        "simulate_timeout": booking_api.simulate_timeout,
        "human_agent_available": orchestrator.escalation.human_agent_available,
    }
