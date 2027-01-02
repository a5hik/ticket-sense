"""Application settings and environment-based configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass

from .constants import LARGE, SMALL


@dataclass(frozen=True, slots=True)
class TicketSenseSettings:
    app_title: str = "TicketSense"
    classifier_prompt_version: str = "v2-fewshot"
    classifier_model: str = SMALL
    agent_model: str = LARGE
    host: str = "127.0.0.1"
    port: int = 8000

    @classmethod
    def from_env(cls) -> TicketSenseSettings:
        return cls(
            app_title=os.getenv("TICKETSENSE_APP_TITLE", "TicketSense"),
            classifier_prompt_version=os.getenv("TICKETSENSE_CLASSIFIER_PROMPT", "v2-fewshot"),
            classifier_model=os.getenv("TICKETSENSE_CLASSIFIER_MODEL", SMALL),
            agent_model=os.getenv("TICKETSENSE_AGENT_MODEL", LARGE),
            host=os.getenv("HOST", "127.0.0.1"),
            port=int(os.getenv("PORT", "8000")),
        )
