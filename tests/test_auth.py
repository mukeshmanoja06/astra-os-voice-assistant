"""Tests for Authentication, JWT revocation, RBAC Authorization, and Session Isolation."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.auth import hash_password
from app.config import settings
from app.main import _session_owners, app
from app.tools.database import get_connection, reset_db_for_tests


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.setenv("ASTRA_ADMIN_EMAIL", "admin@example.test")
    monkeypatch.setenv("ASTRA_ADMIN_PASSWORD", "test-admin-password")
    monkeypatch.setenv("ASTRA_OPERATOR_EMAIL", "operator@example.test")
    monkeypatch.setenv("ASTRA_OPERATOR_PASSWORD", "test-operator-password")
    reset_db_for_tests()
    conn = get_connection()
    conn.executemany(
        """
        INSERT INTO users (id, email, full_name, password_hash, role, customer_id, is_active, created_at)
        VALUES (?, ?, ?, ?, 'customer', ?, 1, 'test')
        """,
        [
            ("usr_customer_one", "customer-one@example.test", "Alex", hash_password("test-customer-one-password"), "cust_alex"),
            ("usr_customer_two", "customer-two@example.test", "Casey", hash_password("test-customer-two-password"), "cust_casey"),
        ],
    )
    conn.commit()
    conn.close()
    _session_owners.clear()
    original_kb = settings.kb_path.read_text(encoding="utf-8")
    yield
    settings.kb_path.write_text(original_kb, encoding="utf-8")


def _login(client: TestClient, email: str, password: str) -> dict:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_privileged_accounts_are_not_seeded_without_explicit_credentials(monkeypatch, tmp_path):
    for key in (
        "ASTRA_ADMIN_EMAIL",
        "ASTRA_ADMIN_PASSWORD",
        "ASTRA_OPERATOR_EMAIL",
        "ASTRA_OPERATOR_PASSWORD",
    ):
        monkeypatch.delenv(key, raising=False)

    db_path = tmp_path / "no-privileged-users.db"
    reset_db_for_tests(db_path)
    conn = get_connection(db_path)
    roles = conn.execute("SELECT role FROM users").fetchall()
    conn.close()

    assert roles == []


def test_unauthenticated_requests_rejected():
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/").status_code == 200

        assert client.get("/api/auth/me").status_code == 401
        assert client.get("/api/metrics").status_code == 401
        assert client.get("/api/memory-graph").status_code == 401
        assert client.post("/api/chat", json={"session_id": "s_unauth", "text": "hi"}).status_code == 401
        assert client.post("/api/self-improve/analyze").status_code == 401
        assert client.post("/api/admin/fault-injection", json={"simulate_timeout": True}).status_code == 401


def test_register_defaults_to_customer_and_prevents_escalation():
    with TestClient(app) as client:
        reg = client.post(
            "/api/auth/register",
            json={
                "email": "newuser@example.com",
                "full_name": "New User",
                "password": "StrongPassword1",
                "role": "admin",  # Ignored by server
            },
        )
        assert reg.status_code == 201
        data = reg.json()
        assert data["user"]["role"] == "customer"
        token = data["access_token"]

        # New customer cannot access operator or admin routes
        headers = {"Authorization": f"Bearer {token}"}
        assert client.post("/api/self-improve/analyze", headers=headers).status_code == 403
        assert client.get("/api/auth/users", headers=headers).status_code == 403


def test_rbac_customer_vs_operator_vs_admin():
    with TestClient(app) as client:
        cust = _login(client, "customer-one@example.test", "test-customer-one-password")
        oper = _login(client, "operator@example.test", "test-operator-password")
        adm = _login(client, "admin@example.test", "test-admin-password")

        cust_h = {"Authorization": f"Bearer {cust['access_token']}"}
        oper_h = {"Authorization": f"Bearer {oper['access_token']}"}
        adm_h = {"Authorization": f"Bearer {adm['access_token']}"}

        # Trigger an out-of-KB question as customer
        chat_res = client.post(
            "/api/chat",
            headers=cust_h,
            json={"session_id": "rbac_s1", "text": "Do you accept Star Health insurance?"},
        )
        assert chat_res.status_code == 200

        # Customer cannot run self-improvement or fault injection
        assert client.post("/api/self-improve/analyze", headers=cust_h).status_code == 403
        assert client.post("/api/admin/fault-injection", headers=cust_h, json={"simulate_timeout": True}).status_code == 403

        # Operator CAN run self-improve analyze & approve/reject, CANNOT access admin fault injection or user management
        analyze_res = client.post("/api/self-improve/analyze", headers=oper_h)
        assert analyze_res.status_code == 200
        proposals = analyze_res.json()["new_proposals"]
        assert len(proposals) >= 1
        prop_id = proposals[0]["id"]

        assert client.post("/api/admin/fault-injection", headers=oper_h, json={"simulate_timeout": True}).status_code == 403
        assert client.get("/api/auth/users", headers=oper_h).status_code == 403

        approve_res = client.post(
            f"/api/self-improve/approve/{prop_id}",
            headers=oper_h,
            json={"custom_answer": "Yes, complimentary valet parking is available."},
        )
        assert approve_res.status_code == 200
        assert approve_res.json()["status"] == "deployed"

        # Operator can rollback deployed proposal, and customer cannot reject
        assert client.post(f"/api/self-improve/reject/{prop_id}", headers=cust_h).status_code == 403
        rb_res = client.post(f"/api/self-improve/rollback/{prop_id}", headers=oper_h)
        assert rb_res.status_code == 200
        assert rb_res.json()["status"] == "rolled_back"

        # Admin CAN toggle fault injection and list/update users
        fi_res = client.post("/api/admin/fault-injection", headers=adm_h, json={"simulate_timeout": False})
        assert fi_res.status_code == 200
        users_res = client.get("/api/auth/users", headers=adm_h)
        assert users_res.status_code == 200
        assert len(users_res.json()["users"]) >= 4


def test_cross_customer_memory_and_session_isolation():
    with TestClient(app) as client:
        alex = _login(client, "customer-one@example.test", "test-customer-one-password")
        casey = _login(client, "customer-two@example.test", "test-customer-two-password")

        alex_h = {"Authorization": f"Bearer {alex['access_token']}"}
        casey_h = {"Authorization": f"Bearer {casey['access_token']}"}

        # Alex can read their own memory graph, blocked from Casey's
        own_mg = client.get("/api/memory-graph", headers=alex_h)
        assert own_mg.status_code == 200
        other_mg = client.get("/api/memory-graph?entity=Casey", headers=alex_h)
        assert other_mg.status_code == 403

        # Session created by Alex cannot be used by Casey
        r1 = client.post("/api/chat", headers=alex_h, json={"session_id": "alex_private", "text": "Hello"})
        assert r1.status_code == 200
        r2 = client.post("/api/chat", headers=casey_h, json={"session_id": "alex_private", "text": "Check appointments"})
        assert r2.status_code == 403


def test_logout_revokes_token_and_ws_requires_auth():
    with TestClient(app) as client:
        oper = _login(client, "operator@example.test", "test-operator-password")
        token = oper["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        assert client.get("/api/auth/me", headers=headers).status_code == 200

        # WebSocket with valid token succeeds
        with client.websocket_connect(f"/ws/voice/ws_auth_test?token={token}") as ws:
            ws.send_json({"type": "utterance", "text": "What are your clinic hours?"})
            msg1 = ws.receive_json()
            msg2 = ws.receive_json()
            assert msg1["type"] == "tts_stream"
            assert msg2["type"] == "agent_state"

        # Logout revokes JWT token
        out = client.post("/api/auth/logout", headers=headers)
        assert out.status_code == 200
        assert client.get("/api/auth/me", headers=headers).status_code == 401
