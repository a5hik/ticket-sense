import unittest
import json
import re

from fastapi.testclient import TestClient

from ticket_sense.helpers import ORDERS, reset_db
from ticket_sense.llm import broken_llm, garbage_llm
from ticket_sense.main import make_app


def happy_llm(messages, model, **kwargs):
    del kwargs
    system = messages[0]["content"]
    latest = messages[-1]["content"]
    conversation = "\n".join(message["content"] for message in messages)
    customer_ticket = next(
        (message["content"] for message in messages if message["content"].startswith("Customer ticket:\n")),
        conversation,
    ).lower()
    if "You classify Kartly" in system:
        text = next((m["content"] for m in messages if m["role"] == "user"), "").lower()
        intent = "cancel_order" if "cancel" in text else "track_order" if "track" in text or "where is" in text else "OTHER"
        return {
            "content": json.dumps({"intent": intent, "confidence": "high", "summary": "test request"}),
            "model": model, "prompt_tokens": 10, "completion_tokens": 5,
            "tokens": 15, "latency_ms": 1.0, "cached": False,
        }
    if "Observation:" not in latest:
        order_id = re.search(r"KRT-\d{6}", latest)
        if order_id:
            return {
                "content": json.dumps({"action": "get_order", "arguments": {"order_id": order_id.group(0)}}),
                "model": model, "prompt_tokens": 10, "completion_tokens": 5,
                "tokens": 15, "latency_ms": 1.0, "cached": False,
            }
    if "cancel" in customer_ticket and '"ok": true' not in latest.lower() and '"ok": false' not in latest.lower():
        order_id = re.search(r"KRT-\d{6}", latest)
        if order_id:
            return {
                "content": json.dumps({"action": "cancel_order", "arguments": {"order_id": order_id.group(0)}}),
                "model": model, "prompt_tokens": 10, "completion_tokens": 5,
                "tokens": 15, "latency_ms": 1.0, "cached": False,
            }
    order_id = re.search(r"KRT-\d{6}", latest)
    action = "CANCEL_ORDER" if "cancel" in customer_ticket else "SHARE_STATUS"
    reply = f"Your order {order_id.group(0)} is available." if order_id else "Your order is available."
    return {
        "content": json.dumps({"final": {"action": action, "reply": reply}}),
        "model": model, "prompt_tokens": 10, "completion_tokens": 5,
        "tokens": 15, "latency_ms": 1.0, "cached": False,
    }


class ApiTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_db()
        self.client = TestClient(make_app(call=happy_llm))

    def test_healthz(self) -> None:
        response = self.client.get("/healthz")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_bad_input_422(self) -> None:
        payloads = [
            {"ticket_id": "T1"},
            {"ticket_id": "T1", "text": ""},
            {"ticket_id": "T1", "text": "x" * 2001},
            {"ticket_id": "T1", "text": "Track", "extra": True},
        ]

        for payload in payloads:
            with self.subTest(payload_keys=sorted(payload)):
                response = self.client.post("/tickets", json=payload)
                self.assertEqual(response.status_code, 422)
                self.assertIn("X-Request-ID", response.headers)

    def test_track_order_happy_path(self) -> None:
        shipped_id = next(order_id for order_id, order in ORDERS.items() if order["status"] == "shipped")

        response = self.client.post(
            "/tickets",
            json={"ticket_id": "T1", "text": f"Where is my order {shipped_id}? Please track it."},
        )
        body = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertIn("X-Request-ID", response.headers)
        self.assertEqual(body["intent"], "track_order")
        self.assertEqual(body["action"], "SHARE_STATUS")
        self.assertFalse(body["needs_human"])
        self.assertIn(shipped_id, body["reply"])

    def test_cancel_order_happy_path(self) -> None:
        placed_id = next(order_id for order_id, order in ORDERS.items() if order["status"] == "placed")

        response = self.client.post(
            "/tickets",
            json={"ticket_id": "T1", "text": f"Please cancel order {placed_id}."},
        )
        body = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["intent"], "cancel_order")
        self.assertEqual(body["action"], "CANCEL_ORDER")
        self.assertFalse(body["needs_human"])

    def test_garbage_model_goes_to_human(self) -> None:
        client = TestClient(make_app(call=garbage_llm))
        response = client.post(
            "/tickets",
            json={"ticket_id": "T1", "text": "Where is my order KRT-123456?"},
        )
        body = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["needs_human"])
        self.assertEqual(body["action"], "ESCALATE")

    def test_model_down_goes_to_human(self) -> None:
        client = TestClient(make_app(call=broken_llm))
        response = client.post(
            "/tickets",
            json={"ticket_id": "T1", "text": "Where is my order KRT-123456?"},
        )
        body = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["needs_human"])
        self.assertEqual(body["action"], "ESCALATE")


if __name__ == "__main__":
    unittest.main()
