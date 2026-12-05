"""Conversation Agent: shapes concise, voice-first, emotionally adapted responses."""

from __future__ import annotations


class ConversationAgent:
    @staticmethod
    def format_voice_response(text: str, style: str = "natural", proactive_offer: str | None = None) -> str:
        clean = " ".join(text.split()).strip()
        if style == "short_empathetic":
            # Keep it ultra-concise and calm when caller is frustrated
            return clean
        if proactive_offer and proactive_offer.lower() not in clean.lower():
            return f"{clean} {proactive_offer}"
        return clean
