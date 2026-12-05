"""Base agent contract for ASTRA OS internal agents."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class AgentResult:
    success: bool
    data: dict[str, Any]
    message: str = ""


class BaseAgent:
    name: str = "BaseAgent"

    def run(self, *args: Any, **kwargs: Any) -> AgentResult:
        raise NotImplementedError
