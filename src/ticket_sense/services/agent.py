"""Intent-aware order-agent service."""

from __future__ import annotations

from typing import Any, Callable

from ..config import TicketSenseSettings
from ..helpers import AgentResult, run_agent
from ..llm import llm


class TicketAgent:
    """Run the tool-using agent with an injected model caller and configured model."""

    def __init__(
        self,
        call: Callable[..., Any] | None = None,
        settings: TicketSenseSettings | None = None,
    ) -> None:
        settings = settings or TicketSenseSettings()
        self._call = llm if call is None else call
        self._model = settings.agent_model

    def handle(self, text: str, intent: str | None) -> AgentResult:
        return run_agent(text, self._model, call=self._call, intent=intent)
