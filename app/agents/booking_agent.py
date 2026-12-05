"""Booking Agent: deterministic execution of book, reschedule, cancel + MCP sync."""

from __future__ import annotations

from typing import Any

from app.agents.base import AgentResult
from app.tools.booking_api import BackendTimeoutError, BookingAPI
from app.tools.mcp_client import MCPClient


class BookingAgent:
    def __init__(self, api: BookingAPI, mcp: MCPClient) -> None:
        self.api = api
        self.mcp = mcp

    def execute_booking(
        self,
        customer_id: str,
        customer_name: str,
        slots: dict[str, Any],
        calendar_provider: str = "Google Calendar",
    ) -> AgentResult:
        try:
            avail = self.api.check_availability(
                provider_name=slots["provider"],
                date=slots["date"],
                time_slot=slots["time_slot"],
            )
            if not avail.get("available"):
                alts = avail.get("alternatives", [])
                return AgentResult(
                    success=False,
                    data={"error": "slot_unavailable", "alternatives": alts},
                    message="Requested slot is unavailable.",
                )

            res = self.api.book_appointment(
                customer_id=customer_id,
                provider_name=slots["provider"],
                appointment_type=slots.get("appointment_type", "General Consultation"),
                date=slots["date"],
                time_slot=slots["time_slot"],
                location=slots.get("location"),
            )
            if not res.get("success"):
                return AgentResult(success=False, data=res, message="Booking failed at backend.")

            # MCP integration: sync calendar + schedule reminder
            self.mcp.call_tool(
                "calendar.sync_event",
                {
                    "customer_name": customer_name,
                    "calendar_provider": calendar_provider,
                    "title": f"{res['appointment_type']} with {res['provider']}",
                    "date": res["date"],
                    "time_slot": res["time_slot"],
                    "location": res["location"],
                },
            )
            self.mcp.call_tool(
                "notifications.send_reminder",
                {
                    "customer_id": customer_id,
                    "appointment_id": res["appointment_id"],
                    "remind_before_minutes": 60,
                },
            )
            return AgentResult(success=True, data=res, message="Appointment verified and booked.")
        except BackendTimeoutError as exc:
            return AgentResult(
                success=False,
                data={"error": "timeout", "detail": str(exc)},
                message="Backend API timed out.",
            )

    def execute_reschedule(
        self,
        customer_id: str,
        appointment_id: str,
        new_date: str,
        new_time_slot: str,
    ) -> AgentResult:
        try:
            res = self.api.reschedule_appointment(
                customer_id=customer_id,
                appointment_id=appointment_id,
                new_date=new_date,
                new_time_slot=new_time_slot,
            )
            if not res.get("success"):
                return AgentResult(success=False, data=res, message="Reschedule failed.")
            return AgentResult(success=True, data=res, message="Appointment rescheduled.")
        except BackendTimeoutError as exc:
            return AgentResult(
                success=False,
                data={"error": "timeout", "detail": str(exc)},
                message="Backend API timed out.",
            )

    def execute_cancel(self, customer_id: str, appointment_id: str) -> AgentResult:
        try:
            res = self.api.cancel_appointment(customer_id=customer_id, appointment_id=appointment_id)
            if not res.get("success"):
                return AgentResult(success=False, data=res, message="Cancellation failed.")
            return AgentResult(success=True, data=res, message="Appointment cancelled.")
        except BackendTimeoutError as exc:
            return AgentResult(
                success=False,
                data={"error": "timeout", "detail": str(exc)},
                message="Backend API timed out.",
            )
