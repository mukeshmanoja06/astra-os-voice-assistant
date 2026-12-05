"""Model Context Protocol (MCP) JSON-RPC 2.0 Server for external Calendar, CRM & Reminder tools."""

from __future__ import annotations

from datetime import datetime
from typing import Any


class AstraMCPServer:
    """MCP-compliant JSON-RPC 2.0 server exposing structured external tools."""

    def __init__(self) -> None:
        self.synced_events: list[dict[str, Any]] = []
        self.crm_logs: list[dict[str, Any]] = []
        self.reminders: list[dict[str, Any]] = []

    def handle_jsonrpc(self, request: dict[str, Any]) -> dict[str, Any]:
        req_id = request.get("id")
        method = request.get("method")
        params = request.get("params", {})

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "tools": [
                        {
                            "name": "calendar.sync_event",
                            "description": "Sync confirmed appointment to user's Google/Apple Calendar",
                            "inputSchema": {
                                "type": "object",
                                "properties": {
                                    "customer_name": {"type": "string"},
                                    "calendar_provider": {"type": "string"},
                                    "title": {"type": "string"},
                                    "date": {"type": "string"},
                                    "time_slot": {"type": "string"},
                                    "location": {"type": "string"},
                                },
                                "required": ["customer_name", "title", "date", "time_slot"],
                            },
                        },
                        {
                            "name": "notifications.send_reminder",
                            "description": "Schedule an SMS/voice reminder for an appointment",
                            "inputSchema": {
                                "type": "object",
                                "properties": {
                                    "customer_id": {"type": "string"},
                                    "appointment_id": {"type": "string"},
                                    "remind_before_minutes": {"type": "integer"},
                                },
                                "required": ["customer_id", "appointment_id"],
                            },
                        },
                        {
                            "name": "crm.log_interaction",
                            "description": "Log call outcome and summary to external CRM",
                            "inputSchema": {
                                "type": "object",
                                "properties": {
                                    "session_id": {"type": "string"},
                                    "customer_id": {"type": "string"},
                                    "summary": {"type": "string"},
                                    "outcome": {"type": "string"},
                                },
                                "required": ["session_id", "summary", "outcome"],
                            },
                        },
                    ]
                },
            }

        if method == "tools/call":
            tool_name = params.get("name")
            args = params.get("arguments", {})
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": self._execute_tool(tool_name, args),
            }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    def _execute_tool(self, tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
        now = datetime.utcnow().isoformat()
        if tool_name == "calendar.sync_event":
            event = {
                "event_id": f"cal_{len(self.synced_events) + 1}",
                "provider": args.get("calendar_provider", "Google Calendar"),
                "title": args.get("title"),
                "date": args.get("date"),
                "time_slot": args.get("time_slot"),
                "location": args.get("location", "Clinic"),
                "synced_at": now,
            }
            self.synced_events.append(event)
            return {"content": [{"type": "text", "text": f"Synced to {event['provider']}"}], "data": event, "isError": False}

        if tool_name == "notifications.send_reminder":
            rem = {
                "reminder_id": f"rem_{len(self.reminders) + 1}",
                "customer_id": args.get("customer_id"),
                "appointment_id": args.get("appointment_id"),
                "remind_before_minutes": args.get("remind_before_minutes", 60),
                "scheduled_at": now,
            }
            self.reminders.append(rem)
            return {"content": [{"type": "text", "text": "Reminder scheduled"}], "data": rem, "isError": False}

        if tool_name == "crm.log_interaction":
            entry = {
                "log_id": f"crm_{len(self.crm_logs) + 1}",
                "session_id": args.get("session_id"),
                "customer_id": args.get("customer_id"),
                "summary": args.get("summary"),
                "outcome": args.get("outcome"),
                "logged_at": now,
            }
            self.crm_logs.append(entry)
            return {"content": [{"type": "text", "text": "CRM interaction logged"}], "data": entry, "isError": False}

        return {"content": [{"type": "text", "text": f"Unknown tool: {tool_name}"}], "isError": True}
