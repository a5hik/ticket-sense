# TicketSense

TicketSense is a FastAPI service that classifies Kartly customer-support tickets and resolves
order, cancellation, and refund requests against a seeded mock order system.

## Setup

```bash
uv sync
export GROQ_API_KEY="<your-key>"
```

The Groq API key is optional for unit tests and stand-in model calls. Live LLM calls use Groq's
OpenAI-compatible endpoint and cache responses locally under the system temporary directory.

## Run

Recommended local development command:

```bash
uv run uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Package entry point:

```bash
uv run ticketsense
```

The hyphenated alias is also available:

```bash
uv run ticket-sense
```

The service listens on `127.0.0.1:8000` by default. Set `HOST` or `PORT` to override the listener.

## API

- `GET /healthz` returns service health.
- `POST /tickets` accepts `{ "ticket_id": "T1", "text": "Where is my order KRT-123456?" }`.
- Ticket responses include `request_id`, `intent`, `action`, `reply`, and `needs_human`.
- Invalid requests return `422` and include `X-Request-ID`.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```