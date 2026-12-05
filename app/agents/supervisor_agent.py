"""Supervisor Agent: intent detection, Hinglish/noise normalization, and entity extraction."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any


class SupervisorAgent:
    """Controls overall conversation understanding, Hinglish support, and slot extraction."""

    HINGLISH_MAP = {
        "kal": "tomorrow",
        "aaj": "today",
        "shaam": "evening",
        "subah": "morning",
        "dopahar": "afternoon",
        "book karni hai": "book appointment",
        "book karna hai": "book appointment",
        "appointment chahiye": "book appointment",
        "cancel karna hai": "cancel appointment",
        "cancel karni hai": "cancel appointment",
        "reschedule karna hai": "reschedule appointment",
        "badalna hai": "reschedule appointment",
        "samay": "time",
        "kitne baje": "what hours",
        "baje": "pm",
        "ke saath": "with",
        "haan": "yes",
        "theek hai": "yes",
        "nahi": "no",
    }

    NOISE_WORDS = ("uh", "um", "umm", "ahh", "like", "you know", "[noise]", "[static]", "...")

    def normalize_speech(self, text: str) -> str:
        cleaned = text.strip()
        lower = cleaned.lower()
        for noise in self.NOISE_WORDS:
            lower = re.sub(rf"\b{re.escape(noise)}\b", " ", lower)
        for hin, eng in self.HINGLISH_MAP.items():
            lower = re.sub(rf"\b{re.escape(hin)}\b", eng, lower)
        return re.sub(r"\s+", " ", lower).strip()

    def detect_intent_and_slots(self, raw_text: str, current_goal: str = "") -> dict[str, Any]:
        norm = self.normalize_speech(raw_text)
        slots: dict[str, Any] = {}

        # Extract PIN (4 digits)
        pin_match = re.search(r"\b(\d{4})\b", norm)
        if pin_match and not re.search(r"\b\d{10}\b", norm):
            slots["pin"] = pin_match.group(1)

        # Extract Phone (10 digits)
        phone_match = re.search(r"\b(\d{10})\b", norm)
        if phone_match:
            slots["identifier"] = phone_match.group(1)

        # Extract Customer Name if mentioned
        for name in ("alex", "casey"):
            if re.search(rf"\b{name}\b", norm):
                slots["identifier"] = name.title()

        # Extract Provider
        if "sharma" in norm:
            slots["provider"] = "Dr. Sharma"
        elif "nair" in norm:
            slots["provider"] = "Dr. Nair"
        elif "kapoor" in norm:
            slots["provider"] = "Dr. Kapoor"

        # Extract Date
        today = datetime.now().date()
        if "today" in norm:
            slots["date"] = today.isoformat()
        elif "tomorrow" in norm:
            slots["date"] = (today + timedelta(days=1)).isoformat()
        else:
            iso_match = re.search(r"\b(202\d-\d{2}-\d{2})\b", norm)
            if iso_match:
                slots["date"] = iso_match.group(1)

        # Extract Time Slot
        time_match = re.search(r"\b(10|11|12|0?[1-9])(?::(\d{2}))?\s*(am|pm)\b", norm)
        if time_match:
            hr = int(time_match.group(1))
            mins = time_match.group(2) or "00"
            ampm = time_match.group(3).upper()
            slots["time_slot"] = f"{hr:02d}:{mins} {ampm}"
        elif "evening" in norm:
            slots["time_slot"] = "06:00 PM"
        elif "morning" in norm:
            slots["time_slot"] = "10:00 AM"
        elif "afternoon" in norm:
            slots["time_slot"] = "02:00 PM"

        # Extract Appointment Type
        if "checkup" in norm or "executive" in norm:
            slots["appointment_type"] = "Executive Health Checkup"
        elif "cardio" in norm or "heart" in norm:
            slots["appointment_type"] = "Cardiology Consultation"
        elif "skin" in norm or "derma" in norm:
            slots["appointment_type"] = "Dermatology Consultation"
        elif "follow" in norm:
            slots["appointment_type"] = "Follow-up Visit"

        # Extract Appointment ID
        apt_match = re.search(r"\b(apt_[a-z0-9]+)\b", norm)
        if apt_match:
            slots["appointment_id"] = apt_match.group(1)

        # Intent classification
        intent = "unknown"
        confidence = 0.55

        if any(k in norm for k in ("human", "representative", "agent", "operator", "talk to someone", "transfer")):
            intent = "human_handoff"
            confidence = 0.96
        elif any(k in norm for k in ("reschedule", "move my appointment", "change my appointment", "postpone")):
            intent = "reschedule_appointment"
            confidence = 0.93
        elif any(k in norm for k in ("cancel", "call off", "delete my appointment")):
            intent = "cancel_appointment"
            confidence = 0.93
        elif any(k in norm for k in ("book", "schedule", "make an appointment", "need an appointment", "want an appointment", "see dr")):
            intent = "book_appointment"
            confidence = 0.94
        elif any(k in norm for k in ("my appointment", "my booking", "upcoming appointment", "check my appointment")):
            intent = "view_appointments"
            confidence = 0.91
        elif any(k in norm for k in ("hour", "open", "close", "where", "location", "address", "fee", "cost", "price", "doctor", "policy", "parking", "wifi", "insurance", "cafeteria")):
            intent = "kb_query"
            confidence = 0.92
        elif any(k in norm for k in ("hi", "hello", "hey", "namaste", "good morning", "good evening")):
            intent = "greeting"
            confidence = 0.95
        elif current_goal and (slots or len(norm.split()) <= 5):
            # Continuation of an active workflow (e.g., answering a missing slot or giving PIN/confirmation)
            intent = current_goal
            confidence = 0.88

        return {
            "normalized_text": norm,
            "intent": intent,
            "confidence": confidence,
            "extracted_slots": slots,
        }
