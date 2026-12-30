"""TicketSense HTTP service and command-line entry point."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any, Callable

from fastapi import FastAPI, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .config import TicketSenseSettings
from .helpers import AgentResult, HOLDING_REPLY
from .services import TicketSenseService
from .services.agent import TicketAgent
from .services.classifier import TicketClassifier

_DEFAULT_SETTINGS = TicketSenseSettings()
PROMPT_VERSION = _DEFAULT_SETTINGS.classifier_prompt_version
CHOSEN_MODEL = _DEFAULT_SETTINGS.classifier_model
AGENT_MODEL = _DEFAULT_SETTINGS.agent_model


class TicketIn(BaseModel):
    ticket_id: str
    text: str = Field(min_length=1, max_length=2000)
    model_config = ConfigDict(extra="forbid")


class TicketOut(BaseModel):
    request_id: str
    intent: str
    action: str
    reply: str
    needs_human: bool


def classify(
    text: str,
    version: str = PROMPT_VERSION,
    model: str = CHOSEN_MODEL,
    call: Callable[..., Any] | None = None,
    call_id: str | None = None,
) -> dict[str, Any]:
    settings = TicketSenseSettings(
        classifier_prompt_version=version,
        classifier_model=model,
    )
    return TicketClassifier(call, settings).classify(text, call_id)


def guarded_agent(
    text: str,
    intent: str | None = None,
    call: Callable[..., Any] | None = None,
) -> AgentResult:
    settings = TicketSenseSettings(agent_model=AGENT_MODEL)
    return TicketAgent(call, settings).handle(text, intent)


def make_app(
    call: Callable[..., Any] | None = None,
    settings: TicketSenseSettings | None = None,
) -> FastAPI:
    settings = settings or TicketSenseSettings.from_env()
    service = TicketSenseService(call=call, settings=settings)
    app = FastAPI(title=settings.app_title)

    def log_json(**fields: Any) -> None:
        print(json.dumps(fields, ensure_ascii=False))

    @app.exception_handler(RequestValidationError)
    async def rejected(request: Request, err: RequestValidationError):
        request_id = uuid.uuid4().hex[:8]
        log_json(event="ticket_rejected", request_id=request_id, path=request.url.path, errors=len(err.errors()))
        return JSONResponse(
            status_code=422,
            headers={"X-Request-ID": request_id},
            content={"request_id": request_id, "detail": jsonable_encoder(err.errors())},
        )

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/tickets", response_model=TicketOut)
    async def ticket(ticket: TicketIn, response: Response) -> TicketOut:
        request_id = uuid.uuid4().hex[:8]
        response.headers["X-Request-ID"] = request_id
        started = time.perf_counter()
        error: str | None = None
        try:
            decision = service.handle(ticket.text)
            intent = decision.intent
            action, reply, needs_human = decision.action, decision.reply, decision.needs_human
        except Exception as err:
            error = type(err).__name__
            intent = "OTHER"
            action, reply, needs_human = "ESCALATE", HOLDING_REPLY, True
        duration_ms = round((time.perf_counter() - started) * 1000)
        log_json(
            event="ticket_done",
            request_id=request_id,
            ticket_id=ticket.ticket_id,
            intent=intent,
            action=action,
            needs_human=needs_human,
            duration_ms=duration_ms,
            error=error,
        )
        return TicketOut(
            request_id=request_id,
            intent=intent,
            action=action,
            reply=reply,
            needs_human=needs_human,
        )

    return app


app = make_app()


def main() -> None:
    """Run the TicketSense FastAPI service."""
    import uvicorn

    settings = TicketSenseSettings.from_env()
    uvicorn.run(app, host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
