"""Use-case orchestration for incoming support tickets."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from ..config import TicketSenseSettings
from ..helpers import AGENT_INTENTS, HOLDING_REPLY
from ..llm import llm
from .agent import TicketAgent
from .classifier import TicketClassifier


@dataclass(frozen=True, slots=True)
class TicketDecision:
    intent: str
    action: str
    reply: str
    needs_human: bool


class TicketSenseService:
    """Coordinate classification and policy-guarded agent handling."""

    def __init__(
        self,
        call: Callable[..., Any] | None = None,
        settings: TicketSenseSettings | None = None,
        classifier: TicketClassifier | None = None,
        agent: TicketAgent | None = None,
    ) -> None:
        self._settings = settings or TicketSenseSettings()
        model_call = llm if call is None else call
        self._classifier = (
            classifier if classifier is not None else TicketClassifier(model_call, self._settings)
        )
        self._agent = agent if agent is not None else TicketAgent(model_call, self._settings)

    def handle(self, text: str) -> TicketDecision:
        classification = self._classifier.classify(
            text,
            call_id="p6",
        )
        intent = classification["intent"]
        if intent in AGENT_INTENTS and not classification["needs_human"]:
            result = self._agent.handle(text, intent)
            return TicketDecision(intent, result.action, result.reply, result.needs_human)
        return TicketDecision(intent, "ESCALATE", HOLDING_REPLY, True)
