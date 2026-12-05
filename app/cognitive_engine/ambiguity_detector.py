"""Ambiguity Detector: identifies missing info and picks ONLY the highest-value question."""

from __future__ import annotations

from typing import Any


QUESTION_BANK: dict[str, str] = {
    "identity": "Could you please share your name or phone number and 4-digit PIN so I can verify your account?",
    "pin": "Could you please share your 4-digit security PIN to verify your identity?",
    "provider": "Which doctor would you like to see — Dr. Sharma, Dr. Nair, or Dr. Kapoor?",
    "date": "What date would you prefer for your appointment?",
    "time_slot": "What time works best for you? We have morning, afternoon, and evening slots.",
    "appointment_type": "What type of consultation is this for, such as an Executive Health Checkup or General Consultation?",
    "new_date": "What new date would you like to move your appointment to?",
    "new_time_slot": "What new time slot would you prefer?",
    "appointment_id": "Which of your upcoming appointments would you like to update?",
}


class AmbiguityDetector:
    def detect_missing(
        self,
        goal: str,
        slots: dict[str, Any],
        is_verified: bool,
        has_identifier: bool = False,
    ) -> list[str]:
        missing: list[str] = []

        if goal in ("book_appointment", "reschedule_appointment", "cancel_appointment", "view_appointments"):
            if not is_verified:
                missing.append("pin" if has_identifier else "identity")

        if goal == "book_appointment":
            for key in ("provider", "date", "time_slot", "appointment_type"):
                if not slots.get(key):
                    missing.append(key)
        elif goal == "reschedule_appointment":
            for key in ("appointment_id", "new_date", "new_time_slot"):
                if not slots.get(key):
                    missing.append(key)
        elif goal == "cancel_appointment":
            if not slots.get("appointment_id"):
                missing.append("appointment_id")

        return missing

    def highest_value_question(self, missing: list[str]) -> str | None:
        if not missing:
            return None
        top = missing[0]
        return QUESTION_BANK.get(top, f"Could you clarify your {top.replace('_', ' ')}?")
