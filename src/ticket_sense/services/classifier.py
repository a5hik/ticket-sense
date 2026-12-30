"""Ticket classification service."""

from __future__ import annotations

from typing import Any, Callable

from ..config import TicketSenseSettings
from ..helpers import build_messages, parse_label
from ..llm import llm


class TicketClassifier:
    """Classify ticket text while keeping model calls replaceable in tests."""

    def __init__(
        self,
        call: Callable[..., Any] | None = None,
        settings: TicketSenseSettings | None = None,
    ) -> None:
        settings = settings or TicketSenseSettings()
        self._call = llm if call is None else call
        self._prompt_version = settings.classifier_prompt_version
        self._model = settings.classifier_model

    def classify(self, text: str, call_id: str | None = None) -> dict[str, Any]:
        try:
            reply = self._call(build_messages(text, self._prompt_version), self._model, call_id=call_id)
            label = parse_label(reply["content"])
        except Exception as err:
            return {
                "intent": "OTHER",
                "confidence": "low",
                "summary": "",
                "valid": False,
                "needs_human": True,
                "decided_by": f"fallback: {type(err).__name__}",
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "latency_ms": 0,
            }
        if label is None:
            return {
                "intent": "OTHER",
                "confidence": "low",
                "summary": "",
                "valid": False,
                "needs_human": True,
                "decided_by": "fallback: invalid AI answer",
                "prompt_tokens": reply.get("prompt_tokens", 0),
                "completion_tokens": reply.get("completion_tokens", 0),
                "latency_ms": reply.get("latency_ms", 0),
            }
        needs_human = label.intent == "OTHER" or label.confidence == "low"
        return {
            "intent": label.intent,
            "confidence": label.confidence,
            "summary": label.summary,
            "valid": True,
            "needs_human": needs_human,
            "decided_by": "ai",
            "prompt_tokens": reply.get("prompt_tokens", 0),
            "completion_tokens": reply.get("completion_tokens", 0),
            "latency_ms": reply.get("latency_ms", 0),
        }
