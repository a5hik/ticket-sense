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
Copy `.env.example` to `.env` to configure the provider key and optional model, prompt, or listener
settings.

## API

- `GET /healthz` returns service health.
- `POST /tickets` accepts `{ "ticket_id": "T1", "text": "Where is my order KRT-123456?" }`.
- Ticket responses include `request_id`, `intent`, `action`, `reply`, and `needs_human`.
- Invalid requests return `422` and include `X-Request-ID`.

## Tests

```bash
uv run python -m unittest discover -s tests -v
```

## Project structure

The FastAPI adapter, configuration, ticket services, model client, and policy helpers are separated
into small modules. The service layer uses dependency-injected classes (`TicketClassifier`,
`TicketAgent`, and `TicketSenseService`) while deterministic policy helpers remain plain functions.
See [the architecture and extension guide](docs/architecture.md) for the request flow and guidance
on adapting this project as a template.
