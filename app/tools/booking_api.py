"""Deterministic Booking, Rescheduling, Cancellation & Verification Backend API."""

from __future__ import annotations

import time
import uuid
from datetime import datetime
from typing import Any

from app.tools.database import get_connection


class BackendTimeoutError(Exception):
    """Raised when a backend API call times out."""


class BookingAPI:
    """Deterministic SQLite-backed appointment and verification API."""

    def __init__(self, simulate_timeout: bool = False) -> None:
        self.simulate_timeout = simulate_timeout

    def _check_timeout(self) -> None:
        if self.simulate_timeout:
            raise BackendTimeoutError("Appointment backend API timed out after 2.5s")

    def verify_caller(self, identifier: str, pin: str | None = None) -> dict[str, Any]:
        """Verify caller identity by name/phone and optional 4-digit PIN."""
        self._check_timeout()
        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT * FROM customers WHERE LOWER(name) = LOWER(?) OR phone = ?",
                (identifier.strip(), identifier.strip()),
            ).fetchone()
            if not row:
                return {"verified": False, "reason": "customer_not_found"}
            if pin is not None and row["pin"] != pin.strip():
                return {"verified": False, "reason": "invalid_pin"}
            if pin is None:
                return {"verified": False, "reason": "pin_required", "customer_name": row["name"]}
            return {
                "verified": True,
                "customer_id": row["id"],
                "name": row["name"],
                "phone": row["phone"],
                "preferences": row["preferences_json"],
            }
        finally:
            conn.close()

    def list_providers(self) -> list[dict[str, Any]]:
        conn = get_connection()
        try:
            rows = conn.execute("SELECT * FROM providers").fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def check_availability(
        self,
        provider_name: str,
        date: str,
        time_slot: str | None = None,
    ) -> dict[str, Any]:
        self._check_timeout()
        conn = get_connection()
        try:
            prov = conn.execute(
                "SELECT * FROM providers WHERE LOWER(name) LIKE LOWER(?)",
                (f"%{provider_name.strip()}%",),
            ).fetchone()
            if not prov:
                return {"available": False, "reason": "provider_not_found", "alternatives": []}

            if time_slot:
                slot = conn.execute(
                    "SELECT * FROM slots WHERE provider_id = ? AND date = ? AND UPPER(time_slot) = UPPER(?)",
                    (prov["id"], date, time_slot.strip()),
                ).fetchone()
                if slot and slot["is_booked"] == 0:
                    return {
                        "available": True,
                        "provider": dict(prov),
                        "date": date,
                        "time_slot": slot["time_slot"],
                    }

            # Return available alternatives on that date
            alts = conn.execute(
                "SELECT time_slot FROM slots WHERE provider_id = ? AND date = ? AND is_booked = 0 ORDER BY id",
                (prov["id"], date),
            ).fetchall()
            return {
                "available": False,
                "reason": "slot_unavailable",
                "provider": dict(prov),
                "date": date,
                "alternatives": [a["time_slot"] for a in alts],
            }
        finally:
            conn.close()

    def book_appointment(
        self,
        customer_id: str,
        provider_name: str,
        appointment_type: str,
        date: str,
        time_slot: str,
        location: str | None = None,
    ) -> dict[str, Any]:
        self._check_timeout()
        conn = get_connection()
        try:
            prov = conn.execute(
                "SELECT * FROM providers WHERE LOWER(name) LIKE LOWER(?)",
                (f"%{provider_name.strip()}%",),
            ).fetchone()
            if not prov:
                return {"success": False, "error": "provider_not_found"}

            # Atomic check & lock inside transaction
            conn.execute("BEGIN IMMEDIATE")
            slot = conn.execute(
                "SELECT * FROM slots WHERE provider_id = ? AND date = ? AND UPPER(time_slot) = UPPER(?) AND is_booked = 0",
                (prov["id"], date, time_slot.strip()),
            ).fetchone()

            if not slot:
                alts = conn.execute(
                    "SELECT time_slot FROM slots WHERE provider_id = ? AND date = ? AND is_booked = 0",
                    (prov["id"], date),
                ).fetchall()
                conn.rollback()
                return {
                    "success": False,
                    "error": "slot_unavailable",
                    "alternatives": [a["time_slot"] for a in alts],
                }

            apt_id = f"apt_{uuid.uuid4().hex[:6]}"
            now_iso = datetime.utcnow().isoformat()
            final_location = location or prov["location"]

            conn.execute("UPDATE slots SET is_booked = 1 WHERE id = ?", (slot["id"],))
            conn.execute(
                """
                INSERT INTO appointments
                (id, customer_id, provider_id, appointment_type, date, time_slot, location, status, reminder_scheduled, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'confirmed', 1, ?, ?)
                """,
                (
                    apt_id,
                    customer_id,
                    prov["id"],
                    appointment_type,
                    date,
                    slot["time_slot"],
                    final_location,
                    now_iso,
                    now_iso,
                ),
            )
            conn.commit()
            return {
                "success": True,
                "appointment_id": apt_id,
                "provider": prov["name"],
                "appointment_type": appointment_type,
                "date": date,
                "time_slot": slot["time_slot"],
                "location": final_location,
                "status": "confirmed",
                "reminder_scheduled": True,
            }
        except Exception as exc:
            conn.rollback()
            return {"success": False, "error": str(exc)}
        finally:
            conn.close()

    def get_customer_appointments(self, customer_id: str) -> list[dict[str, Any]]:
        self._check_timeout()
        conn = get_connection()
        try:
            rows = conn.execute(
                """
                SELECT a.*, p.name AS provider_name, p.specialty
                FROM appointments a
                JOIN providers p ON a.provider_id = p.id
                WHERE a.customer_id = ? AND a.status = 'confirmed'
                ORDER BY a.date, a.time_slot
                """,
                (customer_id,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def reschedule_appointment(
        self,
        customer_id: str,
        appointment_id: str,
        new_date: str,
        new_time_slot: str,
    ) -> dict[str, Any]:
        self._check_timeout()
        conn = get_connection()
        try:
            conn.execute("BEGIN IMMEDIATE")
            apt = conn.execute(
                "SELECT * FROM appointments WHERE id = ? AND customer_id = ? AND status = 'confirmed'",
                (appointment_id, customer_id),
            ).fetchone()
            if not apt:
                conn.rollback()
                return {"success": False, "error": "appointment_not_found_or_unauthorized"}

            new_slot = conn.execute(
                "SELECT * FROM slots WHERE provider_id = ? AND date = ? AND UPPER(time_slot) = UPPER(?) AND is_booked = 0",
                (apt["provider_id"], new_date, new_time_slot.strip()),
            ).fetchone()
            if not new_slot:
                alts = conn.execute(
                    "SELECT time_slot FROM slots WHERE provider_id = ? AND date = ? AND is_booked = 0",
                    (apt["provider_id"], new_date),
                ).fetchall()
                conn.rollback()
                return {
                    "success": False,
                    "error": "new_slot_unavailable",
                    "alternatives": [a["time_slot"] for a in alts],
                }

            # Release old slot & claim new slot
            conn.execute(
                "UPDATE slots SET is_booked = 0 WHERE provider_id = ? AND date = ? AND time_slot = ?",
                (apt["provider_id"], apt["date"], apt["time_slot"]),
            )
            conn.execute("UPDATE slots SET is_booked = 1 WHERE id = ?", (new_slot["id"],))
            now_iso = datetime.utcnow().isoformat()
            conn.execute(
                "UPDATE appointments SET date = ?, time_slot = ?, updated_at = ? WHERE id = ?",
                (new_date, new_slot["time_slot"], now_iso, appointment_id),
            )
            conn.commit()
            return {
                "success": True,
                "appointment_id": appointment_id,
                "new_date": new_date,
                "new_time_slot": new_slot["time_slot"],
                "status": "confirmed",
            }
        except Exception as exc:
            conn.rollback()
            return {"success": False, "error": str(exc)}
        finally:
            conn.close()

    def cancel_appointment(self, customer_id: str, appointment_id: str) -> dict[str, Any]:
        self._check_timeout()
        conn = get_connection()
        try:
            conn.execute("BEGIN IMMEDIATE")
            apt = conn.execute(
                "SELECT * FROM appointments WHERE id = ? AND customer_id = ? AND status = 'confirmed'",
                (appointment_id, customer_id),
            ).fetchone()
            if not apt:
                conn.rollback()
                return {"success": False, "error": "appointment_not_found_or_unauthorized"}

            conn.execute(
                "UPDATE slots SET is_booked = 0 WHERE provider_id = ? AND date = ? AND time_slot = ?",
                (apt["provider_id"], apt["date"], apt["time_slot"]),
            )
            now_iso = datetime.utcnow().isoformat()
            conn.execute(
                "UPDATE appointments SET status = 'cancelled', updated_at = ? WHERE id = ?",
                (now_iso, appointment_id),
            )
            conn.commit()
            return {
                "success": True,
                "appointment_id": appointment_id,
                "status": "cancelled",
            }
        except Exception as exc:
            conn.rollback()
            return {"success": False, "error": str(exc)}
        finally:
            conn.close()
