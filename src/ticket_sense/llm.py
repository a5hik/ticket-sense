"""Groq/OpenAI-compatible client and deterministic stand-in model calls."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import random
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx
from openai import APIConnectionError, APITimeoutError, AsyncOpenAI, InternalServerError, OpenAI, RateLimitError


GROQ_BASE_URL = "https://api.groq.com/openai/v1"
MAX_TOKENS = 800
HTTP_TIMEOUT_S = 30
MAX_TRIES = 3
RETRYABLE = (RateLimitError, APITimeoutError, APIConnectionError, InternalServerError)
USAGE: list[dict[str, Any]] = []

CACHE_DIR = Path(os.getenv("TS_CACHE_DIR", str(Path(tempfile.gettempdir()) / "ticketsense_cache")))
CACHE_DIR.mkdir(parents=True, exist_ok=True)
CACHE_PATH = CACHE_DIR / "llm_cache.json"
try:
    CACHE = json.loads(CACHE_PATH.read_text(encoding="utf8"))
except (FileNotFoundError, json.JSONDecodeError):
    CACHE = {}


def _save_cache() -> None:
    temporary = CACHE_PATH.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(CACHE, ensure_ascii=False), encoding="utf8")
    temporary.replace(CACHE_PATH)


def _key(model: str, messages: list[dict[str, str]], json_mode: bool, max_tokens: int) -> str:
    payload = json.dumps({
        "model": model,
        "messages": messages,
        "json_mode": json_mode,
        "max_tokens": max_tokens,
        "temperature": 0,
    }, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf8")).hexdigest()


def _request(model: str, messages: list[dict[str, str]], json_mode: bool, max_tokens: int) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": 0,
        "max_tokens": max_tokens,
    }
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    if model.startswith("openai/gpt-oss"):
        kwargs["extra_body"] = {"reasoning_effort": "low"}
    return kwargs


def _make_client(async_client: bool = False) -> OpenAI | AsyncOpenAI:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not configured")
    client_type = AsyncOpenAI if async_client else OpenAI
    return client_type(
        base_url=GROQ_BASE_URL,
        api_key=api_key,
        max_retries=0,
        timeout=HTTP_TIMEOUT_S,
    )


def retry_after_of(err: Exception) -> float | None:
    response = getattr(err, "response", None)
    value = getattr(response, "headers", {}).get("retry-after") if response is not None else None
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


def backoff_seconds(attempt: int, retry_after: float | None = None) -> float:
    if retry_after is not None:
        return min(retry_after, 60.0)
    return min(20.0, 2 ** attempt) + random.uniform(0, 1)


def llm(
    messages: list[dict[str, str]],
    model: str,
    json_mode: bool = True,
    max_tokens: int = MAX_TOKENS,
    call_id: str | None = None,
    use: Any = None,
    **_: Any,
) -> dict[str, Any]:
    live = use is None
    client = use or _make_client()
    key = _key(model, messages, json_mode, max_tokens)
    if live and key in CACHE:
        cached = CACHE[key]
        USAGE.append({
            "call_id": call_id,
            "model": model,
            "prompt_tokens": cached["prompt_tokens"],
            "completion_tokens": cached["completion_tokens"],
            "latency_ms": cached["latency_ms"],
            "cached": True,
        })
        return {**cached, "model": model, "cached": True,
                "tokens": cached["prompt_tokens"] + cached["completion_tokens"]}

    for attempt in range(1, MAX_TRIES + 1):
        started = time.perf_counter()
        try:
            response = client.chat.completions.create(**_request(model, messages, json_mode, max_tokens))
            content = response.choices[0].message.content or ""
            usage = getattr(response, "usage", None)
            prompt_tokens = getattr(usage, "prompt_tokens", 0) or 0
            completion_tokens = getattr(usage, "completion_tokens", 0) or 0
            latency_ms = round((time.perf_counter() - started) * 1000, 1)
            result = {
                "content": content,
                "model": model,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "tokens": prompt_tokens + completion_tokens,
                "latency_ms": latency_ms,
                "cached": False,
            }
            if live and content:
                CACHE[key] = {
                    "content": content,
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "latency_ms": latency_ms,
                }
                _save_cache()
            USAGE.append({
                "call_id": call_id,
                "model": model,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "latency_ms": latency_ms,
                "cached": False,
            })
            return result
        except RETRYABLE as err:
            if attempt == MAX_TRIES:
                raise
            time.sleep(backoff_seconds(attempt, retry_after_of(err)))


async def allm(
    messages: list[dict[str, str]],
    model: str,
    json_mode: bool = True,
    max_tokens: int = MAX_TOKENS,
    call_id: str | None = None,
    use: Any = None,
    **_: Any,
) -> dict[str, Any]:
    return llm(messages, model, json_mode, max_tokens, call_id, use)


def garbage_llm(messages: list[dict[str, str]], model: str, **_: Any) -> dict[str, Any]:
    del messages
    return {
        "content": "Sure! I think this is about an order :)",
        "model": model,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "tokens": 0,
        "latency_ms": 0.0,
        "cached": False,
    }


def make_api_error(kind: str) -> Exception:
    request = httpx.Request("POST", GROQ_BASE_URL + "/chat/completions")
    if kind == "429":
        response = httpx.Response(429, headers={"retry-after": "1"}, request=request)
        return RateLimitError("Rate limit reached (simulated)", response=response, body=None)
    if kind == "timeout":
        return APITimeoutError(request=request)
    if kind == "500":
        response = httpx.Response(500, request=request)
        return InternalServerError("Server error (simulated)", response=response, body=None)
    raise ValueError(kind)


def broken_llm(messages: list[dict[str, str]], model: str, **_: Any) -> dict[str, Any]:
    del messages, model
    raise make_api_error("500")
