# Architecture and extension guide

TicketSense is a small layered FastAPI application. It keeps the HTTP boundary,
ticket use case, model integrations, and order-policy helpers separate so the
project can be reused without coupling business logic to FastAPI or a live model.

## Package layout

```text
src/ticket_sense/
  config.py                 Environment-backed application settings
  constants.py              Shared model identifiers
  main.py                   FastAPI app factory, HTTP schemas, CLI entry point
  helpers.py                Order tools, policy checks, prompts, agent loop, verifier
  llm.py                    Model caller, cache, retry behavior, test stand-ins
  services/
    classifier.py           TicketClassifier
    agent.py                TicketAgent
    tickets.py              TicketSenseService and TicketDecision
tests/
  test_api.py               HTTP behavior and failure-path tests
  test_helpers.py           Policy, tool, and verifier tests
  test_services.py          Service composition and dependency-injection tests
```

## Request flow

1. `main.make_app()` builds the FastAPI adapter and injects a `TicketSenseService`.
2. The service classifies a ticket using `TicketClassifier`.
3. For supported intents, `TicketAgent` invokes the tool-using agent with the
   classified intent.
4. The policy resolver reconciles the proposed action with order state, then the
   strict verifier either approves it or escalates it.
5. The API turns the resulting `TicketDecision` into the HTTP response.

`TicketSenseSettings` centralizes model, prompt, listener, and app-title settings.
The service classes accept a model caller and settings, so tests and new adapters
can inject implementations without making network calls.

## Object-oriented design

The stateful orchestration belongs in small service classes: each keeps its model
caller and configuration, and the ticket service composes the classifier and
agent. Pure policy and data helpers remain functions because they do not need
object state; wrapping every helper in a class would add ceremony without improving
testability.

## Reusing this as a template

- Replace the seeded in-memory order data and tools in `helpers.py` with repository
  interfaces and production implementations.
- Keep model-provider details behind the callable interface used by the services.
- Add business actions to the policy and verifier before exposing them through the
  agent prompt.
- Add focused service tests with injected model callers and API tests for transport
  behavior.
- Copy `.env.example` to `.env`; do not commit provider credentials.

Run the test suite with:

```bash
uv run python -m unittest discover -s tests -v
```
