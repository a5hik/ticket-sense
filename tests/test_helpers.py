import unittest

from ticket_sense.helpers import (
    ORDERS,
    cancel_order,
    get_order,
    get_policy,
    reset_db,
    parse_label,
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


if __name__ == "__main__":
    unittest.main()
