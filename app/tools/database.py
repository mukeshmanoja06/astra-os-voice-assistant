"""Deterministic SQLite database layer for ASTRA OS."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from app.config import settings


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or settings.db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path | None = None) -> None:
    conn = get_connection(db_path)
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS customers (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            phone TEXT UNIQUE NOT NULL,
            pin TEXT NOT NULL,
            email TEXT,
            preferences_json TEXT DEFAULT '{}'
        );

        CREATE TABLE IF NOT EXISTS providers (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            specialty TEXT NOT NULL,
            location TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS slots (
            id TEXT PRIMARY KEY,
            provider_id TEXT NOT NULL,
            date TEXT NOT NULL,
            time_slot TEXT NOT NULL,
            is_booked INTEGER DEFAULT 0,
            UNIQUE(provider_id, date, time_slot)
        );

        CREATE TABLE IF NOT EXISTS appointments (
            id TEXT PRIMARY KEY,
            customer_id TEXT NOT NULL,
            provider_id TEXT NOT NULL,
            appointment_type TEXT NOT NULL,
            date TEXT NOT NULL,
            time_slot TEXT NOT NULL,
            location TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'confirmed',
            reminder_scheduled INTEGER DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS call_transcripts (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            customer_id TEXT,
            turns_json TEXT NOT NULL,
            outcome TEXT NOT NULL,
            escalated INTEGER DEFAULT 0,
            failure_reason TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS turn_metrics (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            intent TEXT,
            model_tier TEXT,
            total_turn_ms REAL,
            estimated_cost_usd REAL,
            verified_backend INTEGER,
            escalated INTEGER,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS improvement_proposals (
            id TEXT PRIMARY KEY,
            theme TEXT NOT NULL,
            description TEXT NOT NULL,
            proposed_kb_patch_json TEXT NOT NULL,
            regression_test_json TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending_approval',
            created_at TEXT NOT NULL,
            approved_by TEXT,
            approved_at TEXT
        );

        CREATE TABLE IF NOT EXISTS memory_graph (
            entity TEXT NOT NULL,
            relation TEXT NOT NULL,
            target TEXT NOT NULL,
            confidence REAL DEFAULT 0.8,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (entity, relation, target)
        );

        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            email TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'customer',
            customer_id TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS revoked_tokens (
            jti TEXT PRIMARY KEY,
            expires_at INTEGER NOT NULL
        );
        """
    )
    conn.commit()
    seed_initial_data(conn)
    seed_auth_users(conn)
    conn.close()


def seed_initial_data(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    existing = cur.execute("SELECT COUNT(*) FROM providers").fetchone()[0]
    if existing > 0:
        return

    # Seed customers
    customers = [
        (
            "cust_alex",
            "Alex",
            "0000000001",
            "1111",
            "alex@example.test",
            json.dumps({
                "preferred_time": "evening",
                "calendar": "Google Calendar",
                "concise_mode": True,
                "reminder_opt_in": True,
            }),
        ),
        (
            "cust_casey",
            "Casey",
            "0000000002",
            "2222",
            "casey@example.test",
            json.dumps({"preferred_time": "morning", "calendar": "Apple Calendar"}),
        ),
    ]
    cur.executemany(
        "INSERT INTO customers (id, name, phone, pin, email, preferences_json) VALUES (?, ?, ?, ?, ?, ?)",
        customers,
    )

    # Seed providers
    providers = [
        ("prov_sharma", "Dr. Sharma", "General Medicine", "Indiranagar Flagship Clinic"),
        ("prov_nair", "Dr. Nair", "Cardiology", "Indiranagar Flagship Clinic"),
        ("prov_kapoor", "Dr. Kapoor", "Dermatology", "Koramangala Wellness Hub"),
    ]
    cur.executemany(
        "INSERT INTO providers (id, name, specialty, location) VALUES (?, ?, ?, ?)",
        providers,
    )

    # Seed slots for next 7 days
    today = datetime.now().date()
    times = ["10:00 AM", "11:30 AM", "02:00 PM", "04:00 PM", "06:00 PM", "07:00 PM"]
    slot_rows = []
    for day_offset in range(0, 7):
        d = (today + timedelta(days=day_offset)).isoformat()
        for prov_id, _, _, _ in providers:
            for t in times:
                slot_id = f"slot_{prov_id}_{d}_{t.replace(' ', '').replace(':', '')}"
                slot_rows.append((slot_id, prov_id, d, t, 0))

    cur.executemany(
        "INSERT OR IGNORE INTO slots (id, provider_id, date, time_slot, is_booked) VALUES (?, ?, ?, ?, ?)",
        slot_rows,
    )

    # Seed a confirmed appointment for the first demo customer.
    tomorrow = (today + timedelta(days=1)).isoformat()
    now_iso = datetime.utcnow().isoformat()
    cur.execute(
        """
        INSERT INTO appointments
        (id, customer_id, provider_id, appointment_type, date, time_slot, location, status, reminder_scheduled, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'confirmed', 1, ?, ?)
        """,
        (
            "apt_1001",
            "cust_alex",
            "prov_sharma",
            "Executive Health Checkup",
            tomorrow,
            "06:00 PM",
            "Indiranagar Flagship Clinic",
            now_iso,
            now_iso,
        ),
    )
    cur.execute(
        "UPDATE slots SET is_booked = 1 WHERE provider_id = ? AND date = ? AND time_slot = ?",
        ("prov_sharma", tomorrow, "06:00 PM"),
    )

    # Seed a second customer's appointment for isolation scenarios.
    cur.execute(
        """
        INSERT INTO appointments
        (id, customer_id, provider_id, appointment_type, date, time_slot, location, status, reminder_scheduled, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'confirmed', 1, ?, ?)
        """,
        (
            "apt_2001",
            "cust_casey",
            "prov_nair",
            "Cardiology Follow-up",
            tomorrow,
            "10:00 AM",
            "Indiranagar Flagship Clinic",
            now_iso,
            now_iso,
        ),
    )
    cur.execute(
        "UPDATE slots SET is_booked = 1 WHERE provider_id = ? AND date = ? AND time_slot = ?",
        ("prov_nair", tomorrow, "10:00 AM"),
    )

    # Seed initial Memory Graph for the first demo customer.
    graph_rows = [
        ("Alex", "prefers", "evening appointments", 0.95, now_iso),
        ("Alex", "uses", "Google Calendar", 0.95, now_iso),
        ("Alex", "wants", "productivity reminders", 0.90, now_iso),
        ("Alex", "prefers", "concise responses", 0.92, now_iso),
    ]
    cur.executemany(
        "INSERT OR IGNORE INTO memory_graph (entity, relation, target, confidence, updated_at) VALUES (?, ?, ?, ?, ?)",
        graph_rows,
    )

    conn.commit()


def seed_auth_users(conn: sqlite3.Connection) -> None:
    """Seed privileged accounts only when explicit credentials are configured."""
    cur = conn.cursor()
    configured_accounts = [
        ("usr_admin", "ASTRA_ADMIN_EMAIL", "ASTRA_ADMIN_PASSWORD", "System Admin", "admin"),
        ("usr_operator", "ASTRA_OPERATOR_EMAIL", "ASTRA_OPERATOR_PASSWORD", "ASTRA Operator", "operator"),
    ]
    now_iso = datetime.utcnow().isoformat()
    from app.auth import hash_password

    for user_id, email_key, password_key, full_name, role in configured_accounts:
        email = os.getenv(email_key, "").strip().lower()
        password = os.getenv(password_key, "")
        if bool(email) != bool(password):
            raise ValueError(f"{email_key} and {password_key} must be configured together.")
        if not email:
            continue
        cur.execute(
            """
            INSERT OR IGNORE INTO users
            (id, email, full_name, password_hash, role, customer_id, is_active, created_at)
            VALUES (?, ?, ?, ?, ?, NULL, 1, ?)
            """,
            (user_id, email, full_name, hash_password(password), role, now_iso),
        )
    conn.commit()


def reset_db_for_tests(db_path: Path | None = None) -> None:
    path = db_path or settings.db_path
    if path.exists():
        path.unlink()
    init_db(path)
