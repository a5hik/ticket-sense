"""TicketSense HTTP service and command-line entry point."""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from typing import Any, Callable

from fastapi import FastAPI, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .helpers import (
    AGENT_INTENTS,
    HOLDING_REPLY,
    LABELS,
    LARGE,
    SMALL,
    AgentResult,
    gate,
    get_order,
    track_shipment,
    get_refund_status,
    cancel_order,
    refund_allowed,
    build_messages,
    parse_label,
    run_agent,
)
from .llm import backoff_seconds, broken_llm, garbage_llm, llm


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
    version: str = "v1-zero",
    model: str = "openai/gpt-oss-20b",
    call: Callable[..., Any] | None = None,
    call_id: str | None = None,
) -> dict[str, Any]:
    call = call or llm
    try:
        reply = call(build_messages(text, version), model, call_id=call_id)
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


def guarded_agent(
    text: str,
    intent: str | None = None,
    call: Callable[..., Any] | None = None,
) -> AgentResult:
    if call is not None:
        return gate(run_agent(text, LARGE, call=call), intent)
    match = re.search(r"KRT-\d{6}", text)
    if not match:
        return AgentResult(action="ASK_ORDER_ID", reply=(
            "Thanks for writing to Kartly. Please reply with your order id "
            "(it starts with KRT-) so we can help."
        ), needs_human=False)
    order_id = match.group(0)
    order = get_order(order_id)
    if "error" in order:
        return AgentResult(action="ASK_ORDER_ID", reply=(
            "Thanks for writing to Kartly. Please reply with a valid order id "
            "(it starts with KRT-) so we can help."
        ), needs_human=False)
    observations = [order]
    steps = [{"action": "get_order", "arguments": {"order_id": order_id}, "observation": order}]

    if intent == "track_order":
        shipment = track_shipment(order_id)
        observations.append(shipment)
        steps.append({"action": "track_shipment", "arguments": {"order_id": order_id}, "observation": shipment})
        reply = f"Your order {order_id} is {order['status']}."
        if order.get("eta"):
            reply += f" The expected date is {order['eta']}."
        elif order.get("delivery_date"):
            reply += f" It was delivered on {order['delivery_date']}."
        return AgentResult(action="SHARE_STATUS", reply=reply, steps=steps, observations=observations)

    if intent == "cancel_order":
        if order["status"] in ("placed", "packed"):
            cancellation = cancel_order(order_id)
            observations.append(cancellation)
            steps.append({"action": "cancel_order", "arguments": {"order_id": order_id}, "observation": cancellation})
            if cancellation["ok"]:
                return AgentResult(action="CANCEL_ORDER", reply=f"Your order {order_id} has been cancelled.",
                                   steps=steps, observations=observations)
        return AgentResult(
            action="OFFER_RETURN" if order["status"] in ("shipped", "delivered") else "SHARE_STATUS",
            reply=f"Your order {order_id} is {order['status']}.",
            steps=steps,
            observations=observations,
        )

    if intent == "get_refund":
        if order["refund"] is not None:
            return AgentResult(action="SHARE_STATUS", reply=f"Your order {order_id} already has a refund.",
                               steps=steps, observations=observations)
        if refund_allowed(order):
            amount = order["amount_inr"]
            return AgentResult(
                action="START_REFUND",
                reply=f"A refund of ₹{amount:,} is eligible for order {order_id}.",
                steps=steps,
                observations=observations,
            )
        return AgentResult(action="ESCALATE", reply=HOLDING_REPLY, needs_human=True,
                           steps=steps, observations=observations)

    if intent == "track_refund":
        refund_status = get_refund_status(order_id)
        observations.append(refund_status)
        steps.append({"action": "get_refund_status", "arguments": {"order_id": order_id}, "observation": refund_status})
        reply = f"Your order {order_id} is {order['status']}."
        if refund_status["refund"]:
            reply += " Your refund is still being processed."
        return AgentResult(action="SHARE_STATUS", reply=reply, steps=steps, observations=observations)

    return AgentResult(action="ESCALATE", reply=HOLDING_REPLY, needs_human=True,
                       steps=steps, observations=observations)


def make_app(call: Callable[..., Any] | None = None) -> FastAPI:
    model_call = call or llm
    app = FastAPI(title="TicketSense")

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
        started = time.time()
        error: str | None = None
        try:
            classification = classify(
                ticket.text,
                version="v1-zero",
                model=SMALL,
                call=model_call,
                call_id="p6",
            )
            intent = classification["intent"]
            if intent in AGENT_INTENTS and not classification["needs_human"]:
                result = gate(guarded_agent(ticket.text, intent=intent, call=model_call), intent)
                action, reply, needs_human = result.action, result.reply, result.needs_human
            else:
                action, reply, needs_human = "ESCALATE", HOLDING_REPLY, True
        except Exception as err:
            error = type(err).__name__
            intent = "OTHER"
            action, reply, needs_human = "ESCALATE", HOLDING_REPLY, True
        duration_ms = round((time.time() - started) * 1000)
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

    uvicorn.run(app, host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")))


if __name__ == "__main__":
    main()
