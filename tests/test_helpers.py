import json
import unittest

from ticket_sense.helpers import (
    AgentResult,
    DB,
    ORDERS,
    cancel_order,
    gate,
    get_order,
    get_policy,
    reset_db,
    parse_label,
    resolve_agent_result,
    run_agent,
)


class HelperTests(unittest.TestCase):
    def setUp(self) -> None:
        reset_db()

    def test_get_order_returns_copy(self) -> None:
        order_id = next(iter(ORDERS))
        result = get_order(order_id)

        self.assertEqual(result["order_id"], order_id)
        self.assertIn("days_since_delivery", result)

    def test_cancel_order_only_changes_eligible_order(self) -> None:
        placed_id = next(order_id for order_id, order in ORDERS.items() if order["status"] == "placed")

        first = cancel_order(placed_id)
        second = cancel_order(placed_id)

        self.assertTrue(first["ok"])
        self.assertFalse(second["ok"])
        self.assertEqual(get_order(placed_id)["status"], "cancelled")

    def test_unknown_order_and_policy(self) -> None:
        self.assertEqual(get_order("KRT-000000"), {"error": "order not found"})
        self.assertIn("refund", get_policy("refund")["policy"])
        self.assertIn("valid_topics", get_policy("unknown"))

    def test_parse_label_rejects_unknown_and_extra_fields(self) -> None:
        valid = parse_label(
            '{"reasoning":"parcel location","intent":"track_order","confidence":"low","summary":"Track parcel"}'
        )
        self.assertIsNotNone(valid)
        self.assertEqual(valid.intent, "track_order")
        self.assertIsNone(parse_label('{"intent":"refund_please","confidence":"high","summary":"wants money"}'))
        self.assertIsNone(parse_label(
            '{"intent":"track_order","confidence":"high","summary":"Track","priority":1}'
        ))

    def test_gate_escalates_cancel_without_successful_tool_step(self) -> None:
        result = gate(
            AgentResult(action="CANCEL_ORDER", reply="Cancelled."),
            intent="cancel_order",
        )

        self.assertEqual(result.action, "ESCALATE")
        self.assertTrue(result.needs_human)

    def test_policy_reconciliation_rolls_back_wrong_intent_cancellation(self) -> None:
        order_id = next(order_id for order_id, order in ORDERS.items() if order["status"] == "placed")
        order = get_order(order_id)
        cancellation = cancel_order(order_id)
        result = AgentResult(
            action="CANCEL_ORDER",
            reply=f"Your order {order_id} has been cancelled.",
            steps=[
                {"action": "get_order", "arguments": {"order_id": order_id}, "observation": order},
                {"action": "cancel_order", "arguments": {"order_id": order_id}, "observation": cancellation},
            ],
            observations=[order, cancellation],
        )

        reconciled = resolve_agent_result(result, "track_order", f"Track order {order_id}")

        self.assertEqual(reconciled.action, "SHARE_STATUS")
        self.assertEqual(DB[order_id]["status"], "placed")
        self.assertNotIn("cancelled", reconciled.reply.lower())

    def test_policy_reconciliation_enforces_eligible_cancellation(self) -> None:
        order_id = next(order_id for order_id, order in ORDERS.items() if order["status"] == "placed")
        order = get_order(order_id)
        result = AgentResult(
            action="SHARE_STATUS",
            reply=f"Your order {order_id} is placed.",
            steps=[{"action": "get_order", "arguments": {"order_id": order_id}, "observation": order}],
            observations=[order],
        )

        reconciled = resolve_agent_result(result, "cancel_order", f"Cancel order {order_id}")

        self.assertEqual(reconciled.action, "CANCEL_ORDER")
        self.assertEqual(DB[order_id]["status"], "cancelled")

    def test_run_agent_includes_classified_intent_in_context(self) -> None:
        seen_messages: list[dict[str, str]] = []

        def call(messages, model, **kwargs):
            del model, kwargs
            seen_messages.extend(messages)
            return {"content": json.dumps({"final": {"action": "ASK_ORDER_ID", "reply": "Need order id."}})}

        result = run_agent("Please track my order.", "test-model", call=call, intent="track_order")

        self.assertEqual(result.action, "ASK_ORDER_ID")
        self.assertIn("Classified intent: track_order", seen_messages[-1]["content"])


if __name__ == "__main__":
    unittest.main()
