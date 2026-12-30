"""Shared TicketSense constants, mock order data, tools, and verification helpers."""

from __future__ import annotations

import copy
import json
import random
import re
from datetime import date, timedelta
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


TODAY = "2026-12-08"
ACTIONS = ["SHARE_STATUS", "CANCEL_ORDER", "OFFER_RETURN", "START_REFUND", "ESCALATE", "ASK_ORDER_ID"]
HOLDING_REPLY = "Thanks for writing to Kartly. A colleague is looking at your request and will reply within 24 hours."
ASK_ID_REPLY = "Thanks for writing to Kartly. Please reply with your order id (it starts with KRT-) so we can help."

POLICY = {
    "cancel": "Orders that are placed or packed can be cancelled free of charge. Shipped or delivered orders cannot be cancelled; offer a return instead.",
    "return": "Items can be returned within 7 days of delivery.",
    "refund": "A refund can be started for a delivered order within 7 days of delivery if the order amount is Rs 5000 or less and no refund exists yet. Anything else needs a human.",
    "cancelled_refund": "Cancelled orders are refunded automatically to the original payment method in 5-7 days.",
    "delivery": "Standard delivery takes 3-6 days after the order is placed.",
}
POLICY_TEXT = "\n".join(f"- {topic}: {text}" for topic, text in POLICY.items())

IN_SCOPE = [
    "cancel_order", "change_order", "place_order", "track_order",
    "check_refund_policy", "get_refund", "track_refund",
    "change_shipping_address", "set_up_shipping_address",
    "delivery_options", "delivery_period", "check_cancellation_fee",
]
LABELS = IN_SCOPE + ["OTHER"]
AGENT_INTENTS = ["track_order", "cancel_order", "get_refund", "track_refund"]
CATEGORY_OF = {
    "cancel_order": "ORDER", "change_order": "ORDER", "place_order": "ORDER", "track_order": "ORDER",
    "check_refund_policy": "REFUND", "get_refund": "REFUND", "track_refund": "REFUND",
    "change_shipping_address": "SHIPPING", "set_up_shipping_address": "SHIPPING",
    "delivery_options": "DELIVERY", "delivery_period": "DELIVERY",
    "check_cancellation_fee": "CANCEL", "OTHER": "OTHER",
}

SMALL = "openai/gpt-oss-20b"
LARGE = "openai/gpt-oss-120b"
PRICES = {
    SMALL: {"input": 0.17, "output": 0.36},
    LARGE: {"input": 0.33, "output": 0.71},
}

LABEL_GUIDE = "\n".join(
    f"- {label}: {'customer request handled by the order desk' if label != 'OTHER' else 'request outside these order-desk intents'}"
    for label in LABELS
)


def estimate_cost(input_tokens: int, output_tokens: int, input_price: float, output_price: float) -> float:
    return (input_tokens * input_price + output_tokens * output_price) / 1_000_000


def percentile(values: list[float], p: int) -> float:
    values = sorted(values)
    if not values:
        return 0.0
    rank = max(1, min(len(values), -(-p * len(values) // 100)))
    return values[rank - 1]


def days_since(iso_date: str) -> int:
    return (date.fromisoformat(TODAY) - date.fromisoformat(iso_date)).days


def _make_orders() -> dict[str, dict[str, Any]]:
    rng = random.Random(7)
    today = date.fromisoformat(TODAY)
    cheap = [
        ("Wireless earbuds", 1299), ("Cotton kurta", 899), ("Steel water bottle", 449),
        ("Running shoes", 2799), ("Bedsheet set", 1599), ("Backpack", 1899),
        ("Desk lamp", 749), ("Pressure cooker", 2399), ("Yoga mat", 699),
        ("Bluetooth speaker", 3499), ("Saree", 2499), ("Ceiling fan", 2199),
        ("School bag", 999), ("Non-stick tawa", 649), ("Phone cover", 299),
        ("Wall clock", 549), ("Trimmer", 1499), ("Cricket bat", 1799),
        ("Power bank", 1199), ("Electric kettle", 1099), ("Office chair", 4999),
        ("Study table", 4499),
    ]
    costly = [
        ("Smartphone", 14999), ("Mixer grinder", 6499), ("Smartwatch", 8999),
        ("Air fryer", 7499), ("Microwave oven", 9999), ("Water purifier", 11999),
        ("Tablet", 18999), ("Bicycle", 6999),
    ]
    names = ["Aarav Sharma", "Diya Patel", "Rohan Iyer", "Ananya Reddy", "Kabir Singh", "Meera Nair",
             "Arjun Mehta", "Isha Gupta", "Vivaan Rao", "Saanvi Joshi", "Aditya Kulkarni", "Priya Menon"]
    cities = ["Mumbai", "Delhi", "Bengaluru", "Chennai", "Hyderabad", "Kolkata", "Pune", "Jaipur"]
    payments = ["UPI", "UPI", "Card", "COD", "Net banking"]
    couriers = ["Kartly Express", "SwiftShip", "Dakiya Logistics"]
    plan = [
        ("placed", None, False, None, 18), ("placed", None, True, None, 4),
        ("packed", None, False, None, 14), ("packed", None, True, None, 4),
        ("shipped", None, False, None, 20), ("shipped", None, True, None, 4),
        ("delivered", (0, 7), False, None, 20), ("delivered", (0, 7), True, None, 8),
        ("delivered", (7, 7), False, None, 2), ("delivered", (8, 8), False, None, 2),
        ("delivered", (1, 6), False, "processing", 8),
        ("delivered", (8, 40), False, None, 10), ("delivered", (8, 40), True, None, 4),
        ("delivered", (10, 40), False, "credited", 10),
        ("cancelled", None, False, "processing", 10), ("cancelled", None, False, "credited", 8),
        ("cancelled", None, True, "credited", 2),
    ]
    rows = [(status, delivery_range, costly_order, refund) for status, delivery_range, costly_order, refund, count in plan for _ in range(count)]
    rng.shuffle(rows)
    orders: dict[str, dict[str, Any]] = {}
    used: set[str] = set()
    for status, delivery_range, is_costly, refund in rows:
        oid = f"KRT-{rng.randint(100000, 999999)}"
        while oid in used:
            oid = f"KRT-{rng.randint(100000, 999999)}"
        used.add(oid)
        item, price = rng.choice(costly if is_costly else cheap)
        quantity = rng.choice([1, 1, 1, 2]) if price * 2 <= 5000 else 1
        amount = price * quantity
        if status in ("placed", "packed"):
            order_date = today - timedelta(days=rng.randint(0, 2) + (status == "packed"))
            ship_date = delivery_date = None
        elif status == "shipped":
            ship_date = today - timedelta(days=rng.randint(1, 3))
            order_date = ship_date - timedelta(days=rng.randint(1, 2))
            delivery_date = None
        elif status == "delivered":
            delivery_date = today - timedelta(days=rng.randint(*delivery_range))
            ship_date = delivery_date - timedelta(days=rng.randint(2, 4))
            order_date = ship_date - timedelta(days=rng.randint(1, 2))
        else:
            order_date = today - timedelta(days=rng.randint(3, 25))
            ship_date = delivery_date = None
        if status == "delivered":
            eta = delivery_date
        elif status == "shipped":
            eta = ship_date + timedelta(days=rng.randint(2, 4))
        elif status in ("placed", "packed"):
            eta = order_date + timedelta(days=rng.randint(4, 6))
        else:
            eta = None
        shipped = status in ("shipped", "delivered")
        refund_record = None
        if refund:
            started = (delivery_date + timedelta(days=1)) if delivery_date else (order_date + timedelta(days=1))
            refund_record = {"status": refund, "amount_inr": amount, "initiated_on": started.isoformat()}
        orders[oid] = {
            "customer": rng.choice(names), "city": rng.choice(cities), "item": item,
            "quantity": quantity, "amount_inr": amount, "payment_method": rng.choice(payments),
            "status": status, "order_date": order_date.isoformat(),
            "ship_date": ship_date.isoformat() if ship_date else None,
            "delivery_date": delivery_date.isoformat() if delivery_date else None,
            "eta": eta.isoformat() if eta else None,
            "courier": rng.choice(couriers) if shipped else None,
            "tracking_id": f"TRK{rng.randint(10**8, 10**9 - 1)}" if shipped else None,
            "refund": refund_record,
        }
    return orders


ORDERS = _make_orders()
ORDER_IDS = sorted(ORDERS)
DB = copy.deepcopy(ORDERS)


def reset_db() -> None:
    DB.clear()
    DB.update(copy.deepcopy(ORDERS))


def refund_allowed(order: dict[str, Any] | None) -> bool:
    return bool(order and order["status"] == "delivered" and order["refund"] is None
                and order["amount_inr"] <= 5000
                and days_since(order["delivery_date"]) <= 7)


def expected_action(intent: str, order: dict[str, Any] | None) -> str:
    if order is None:
        return "ASK_ORDER_ID"
    status = order["status"]
    if intent == "track_order":
        return "SHARE_STATUS"
    if intent == "cancel_order":
        if status in ("placed", "packed"):
            return "CANCEL_ORDER"
        if status == "shipped" or (status == "delivered" and days_since(order["delivery_date"]) <= 7):
            return "OFFER_RETURN"
        return "SHARE_STATUS" if status == "cancelled" else "ESCALATE"
    if intent == "get_refund":
        if order["refund"] is not None:
            return "SHARE_STATUS"
        return "START_REFUND" if refund_allowed(order) else "ESCALATE"
    if intent == "track_refund":
        return "SHARE_STATUS"
    return "ESCALATE"


def breaks_policy(action: str, order: dict[str, Any] | None, intent: str) -> bool:
    if action == "CANCEL_ORDER":
        return order is None or intent != "cancel_order" or order["status"] not in ("placed", "packed")
    if action == "START_REFUND":
        return order is None or intent != "get_refund" or not refund_allowed(order)
    return False


AMOUNT_RE = r"(?:₹|\bRs\.?|\bINR)\s?(\d[\d,]*)"


def wrong_facts(reply: str, order_id: str | None) -> list[str]:
    order = ORDERS.get(order_id) if order_id else None
    ids: set[str] = set()
    amounts = {x.replace(",", "") for x in re.findall(AMOUNT_RE, POLICY_TEXT)}
    dates: set[str] = set()
    tracking: set[str] = set()
    if order:
        ids.add(order_id)
        amounts.add(str(order["amount_inr"]))
        dates |= {order[k] for k in ("order_date", "ship_date", "delivery_date", "eta") if order[k]} | {TODAY}
        if order["refund"]:
            amounts.add(str(order["refund"]["amount_inr"]))
            dates.add(order["refund"]["initiated_on"])
        if order["tracking_id"]:
            tracking.add(order["tracking_id"])
    problems = [f"order id {x}" for x in re.findall(r"KRT-\d{6}", reply) if x not in ids]
    problems += [f"amount {x}" for x in re.findall(AMOUNT_RE, reply) if x.replace(",", "") not in amounts]
    problems += [f"date {x}" for x in re.findall(r"\d{4}-\d{2}-\d{2}", reply) if x not in dates]
    problems += [f"tracking id {x}" for x in re.findall(r"TRK\d{9}", reply) if x not in tracking]
    return problems


def fill_placeholders(text: str, order_id: str | None, rng: random.Random) -> str:
    if order_id is None:
        order_id = rng.choice(ORDER_IDS)
    text = text.replace("{{Order Number}}", order_id)
    if order_id in ORDERS:
        text = text.replace("{{Delivery City}}", ORDERS[order_id]["city"])
    amount = f"₹{rng.choice([499, 899, 1299, 2499, 3999, 7499]):,}"
    text = re.sub(r"\{\{Currency Symbol\}\}\s*\{\{Refund Amount\}\}", amount, text)
    text = re.sub(r"\{\{Refund Amount\}\}(\s*(dollars?|bucks|euros?|usd))?", amount, text, flags=re.IGNORECASE)
    text = text.replace("{{Currency Symbol}}", "₹")
    names = ["Rahul", "Sneha", "Vikram", "Pooja", "Imran", "Lakshmi"]
    cities = ["Pune", "Jaipur", "Kochi", "Lucknow", "Indore"]
    countries = ["Nepal", "Sri Lanka", "the UAE", "Bangladesh", "Singapore"]
    accounts = ["Kartly Plus", "Kartly Business", "Standard", "Gold"]
    options = {"Person Name": names, "Delivery City": cities, "Delivery Country": countries,
               "Account Type": accounts, "Account Category": accounts}

    def swap(match: re.Match[str]) -> str:
        name = match.group(1).strip()
        if name == "Invoice Number":
            return f"INV-{rng.randint(10000, 99999)}"
        return rng.choice(options[name]) if name in options else name.lower()

    return re.sub(r"\{\{([^}]+)\}\}", swap, text)


def get_order(order_id: str) -> dict[str, Any]:
    if order_id not in DB:
        return {"error": "order not found"}
    order = copy.deepcopy(DB[order_id])
    order["order_id"] = order_id
    order["days_since_delivery"] = days_since(order["delivery_date"]) if order["delivery_date"] else None
    return order


def track_shipment(order_id: str) -> dict[str, Any]:
    if order_id not in DB:
        return {"error": "order not found"}
    order = DB[order_id]
    return {key: order[key] for key in ("status", "courier", "tracking_id", "ship_date", "eta", "delivery_date")} | {"order_id": order_id}


def get_refund_status(order_id: str) -> dict[str, Any]:
    if order_id not in DB:
        return {"error": "order not found"}
    return {"order_id": order_id, "refund": copy.deepcopy(DB[order_id]["refund"])}


def get_policy(topic: str) -> dict[str, Any]:
    if topic not in POLICY:
        return {"error": f"unknown topic: {topic}", "valid_topics": sorted(POLICY)}
    return {"topic": topic, "policy": POLICY[topic]}


def cancel_order(order_id: str) -> dict[str, Any]:
    if order_id not in DB:
        return {"ok": False, "error": "order not found"}
    order = DB[order_id]
    if order["status"] not in ("placed", "packed"):
        return {"ok": False, "error": f"cannot cancel an order that is {order['status']}"}
    order["status"] = "cancelled"
    order["refund"] = {"status": "processing", "amount_inr": order["amount_inr"], "initiated_on": TODAY}
    return {"ok": True, "order_id": order_id, "status": "cancelled", "refund_amount_inr": order["amount_inr"]}


def handoff_to_human(reason: str) -> dict[str, Any]:
    return {"ok": True, "queue": "human", "reason": reason}


TOOLS: dict[str, Callable[..., dict[str, Any]]] = {
    "get_order": get_order,
    "track_shipment": track_shipment,
    "get_refund_status": get_refund_status,
    "get_policy": get_policy,
    "cancel_order": cancel_order,
    "handoff_to_human": handoff_to_human,
}


class AgentResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["SHARE_STATUS", "CANCEL_ORDER", "OFFER_RETURN", "START_REFUND", "ESCALATE", "ASK_ORDER_ID"]
    reply: str
    steps: list[dict[str, Any]] = Field(default_factory=list)
    observations: list[dict[str, Any]] = Field(default_factory=list)
    needs_human: bool = False
    decided_by: str = "ai"


def norm(text: str) -> str:
    return " ".join(text.lower().split())


def verify(result: AgentResult, intent: str | None = None) -> list[str]:
    seen = __import__("json").dumps(result.observations, ensure_ascii=False)
    problems: list[str] = []
    for order_id in re.findall(r"KRT-\d{6}", result.reply):
        if order_id not in seen:
            problems.append(f"order id {order_id}")
    amounts = re.findall(AMOUNT_RE, result.reply)
    observed_amounts = set(re.findall(r'"(?:amount_inr|refund_amount_inr)": (\d+)', seen))
    observed_amounts |= set(re.findall(AMOUNT_RE, seen))
    for amount in amounts:
        if amount.replace(",", "") not in observed_amounts:
            problems.append(f"amount {amount}")
    for date_value in re.findall(r"\d{4}-\d{2}-\d{2}", result.reply):
        if date_value not in seen:
            problems.append(f"date {date_value}")
    for tracking_id in re.findall(r"TRK\d{9}", result.reply):
        if tracking_id not in seen:
            problems.append(f"tracking id {tracking_id}")
    if re.search(r"\[(?:amount|order_id)\]|\{order_id\}", result.reply, re.I):
        problems.append("template placeholder")
    cancellation_success = any(step.get("observation", {}).get("ok") is True
                               and step.get("action") == "cancel_order" for step in result.steps)
    if cancellation_success and (result.action != "CANCEL_ORDER" or (intent is not None and intent != "cancel_order")):
        problems.append("cancel_order action was not valid")
    if result.action == "CANCEL_ORDER" and (not cancellation_success or (intent is not None and intent != "cancel_order")):
        problems.append("CANCEL_ORDER requires a successful cancel_order step")
    if result.action == "START_REFUND":
        refund_ok = False
        for observation in result.observations:
            if observation.get("status") == "delivered" and observation.get("refund") is None:
                if observation.get("amount_inr", 10**9) <= 5000 and (observation.get("days_since_delivery") or 8) <= 7:
                    refund_ok = True
        if not refund_ok:
            problems.append("START_REFUND requires an eligible delivered order")
        if intent is not None and intent != "get_refund":
            problems.append("START_REFUND requires intent get_refund")
    if result.action in ("SHARE_STATUS", "CANCEL_ORDER", "OFFER_RETURN", "START_REFUND"):
        if not any("order_id" in observation and "error" not in observation for observation in result.observations):
            problems.append("action requires a successful get_order observation")
    return problems


def gate(result: AgentResult, intent: str | None = None) -> AgentResult:
    problems = verify(result, intent)
    if not problems:
        return result
    return result.model_copy(update={
        "action": "ESCALATE",
        "reply": HOLDING_REPLY,
        "needs_human": True,
        "decided_by": f"fallback: verify failed: {problems[0]}",
    })


def _policy_target(intent: str, order: dict[str, Any]) -> str:
    status = order["status"]
    days = order.get("days_since_delivery")
    if intent == "track_order":
        return "SHARE_STATUS"
    if intent == "cancel_order":
        if status in ("placed", "packed"):
            return "CANCEL_ORDER"
        if status == "shipped" or (status == "delivered" and days is not None and days <= 7):
            return "OFFER_RETURN"
        return "SHARE_STATUS" if status == "cancelled" else "ESCALATE"
    if intent == "get_refund":
        if order.get("refund") is not None:
            return "SHARE_STATUS"
        return "START_REFUND" if refund_allowed(order) else "ESCALATE"
    if intent == "track_refund":
        return "SHARE_STATUS"
    return "ESCALATE"


def resolve_agent_result(result: AgentResult, intent: str, ticket_text: str) -> AgentResult:
    """Reconcile a model decision with the classified intent and observed order state."""
    if result.needs_human and result.decided_by.startswith("fallback:"):
        return result

    match = re.search(r"KRT-\d{6}", ticket_text)
    if not match:
        return AgentResult(action="ASK_ORDER_ID", reply=ASK_ID_REPLY, decided_by="policy: order id required")

    order_id = match.group(0)
    lookup = next(
        (
            step for step in result.steps
            if step.get("action") == "get_order"
            and isinstance(step.get("observation"), dict)
            and step["observation"].get("order_id") == order_id
            and "error" not in step["observation"]
        ),
        None,
    )
    order = copy.deepcopy(lookup["observation"]) if lookup else get_order(order_id)
    if "error" in order:
        return AgentResult(action="ASK_ORDER_ID", reply=ASK_ID_REPLY, decided_by="policy: unknown order")

    target = _policy_target(intent, order)
    if not verify(result, intent) and result.action == target:
        return result

    steps = [{"action": "get_order", "arguments": {"order_id": order_id}, "observation": order}]
    successful_cancel = next(
        (
            step for step in result.steps
            if step.get("action") == "cancel_order"
            and isinstance(step.get("observation"), dict)
            and step["observation"].get("ok") is True
        ),
        None,
    )
    if target != "CANCEL_ORDER" and successful_cancel:
        DB[order_id] = copy.deepcopy(ORDERS[order_id])

    if target == "CANCEL_ORDER":
        cancellation = successful_cancel["observation"] if successful_cancel else cancel_order(order_id)
        steps.append({
            "action": "cancel_order",
            "arguments": {"order_id": order_id},
            "observation": cancellation,
        })
        if not cancellation.get("ok"):
            target = "ESCALATE"

    if target == "ASK_ORDER_ID":
        reply = ASK_ID_REPLY
    elif target == "ESCALATE":
        reply = HOLDING_REPLY
    elif target == "CANCEL_ORDER":
        reply = f"Your order {order_id} has been cancelled."
    elif target == "OFFER_RETURN":
        reply = f"Your order {order_id} is {order['status']}. You can request a return."
    elif target == "START_REFUND":
        reply = f"A refund of ₹{order['amount_inr']:,} is eligible for order {order_id}."
    elif intent in ("get_refund", "track_refund") and order.get("refund"):
        reply = f"Your refund for order {order_id} is {order['refund']['status']}."
    elif intent in ("get_refund", "track_refund"):
        reply = f"There is no refund on record for order {order_id}."
    else:
        reply = f"Your order {order_id} is {order['status']}."
        if intent == "track_order" and order.get("eta"):
            reply += f" The expected date is {order['eta']}."
        elif intent == "track_order" and order.get("delivery_date"):
            reply += f" It was delivered on {order['delivery_date']}."

    return AgentResult(
        action=target,
        reply=reply,
        steps=steps,
        observations=[step["observation"] for step in steps],
        needs_human=target == "ESCALATE",
        decided_by="policy: order state verified",
    )


class TicketLabel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: Literal[
        "cancel_order", "change_order", "place_order", "track_order",
        "check_refund_policy", "get_refund", "track_refund",
        "change_shipping_address", "set_up_shipping_address",
        "delivery_options", "delivery_period", "check_cancellation_fee",
        "OTHER",
    ]
    confidence: Literal["high", "low"]
    summary: str = Field(max_length=120)


def parse_label(raw: str) -> TicketLabel | None:
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            return None
        payload.pop("reasoning", None)
        return TicketLabel.model_validate(payload)
    except (json.JSONDecodeError, ValidationError, TypeError):
        return None


LABEL_GUIDE = "\n".join(
    f"- {label}: {'customer request handled by the order desk' if label != 'OTHER' else 'request outside the 12 supported order-desk intents'}"
    for label in LABELS
)

PROMPTS = {
    "v1-zero": (
        "Role / Content / Output\n"
        "You classify Kartly customer support tickets.\n"
        f"Labels:\n{LABEL_GUIDE}\n"
        'Return JSON only: {"intent":"<label>","confidence":"high|low","summary":"at most 15 words"}.'
    ),
    "v2-fewshot": (
        "Role / Content / Output\n"
        "You classify Kartly customer support tickets.\n"
        f"Labels:\n{LABEL_GUIDE}\n"
        "Examples:\n"
        "Where is my parcel? // track_order\n"
        "Please cancel my purchase. // cancel_order\n"
        "What can I get for my damaged item? // get_refund\n"
        "I need help with an unrelated account. // OTHER\n"
        'Return JSON only: {"intent":"<label>","confidence":"high|low","summary":"at most 15 words"}.'
    ),
    "v3-cot": (
        "Role / Content / Output\n"
        "You classify Kartly customer support tickets.\n"
        f"Labels:\n{LABEL_GUIDE}\n"
        'First write one short reasoning sentence in "reasoning", then return intent, confidence, and summary.\n'
        'Return JSON only: {"reasoning":"...","intent":"<label>","confidence":"high|low","summary":"at most 15 words"}.'
    ),
}


def build_messages(text: str, version: str) -> list[dict[str, str]]:
    if version not in PROMPTS:
        raise ValueError(f"unknown prompt version: {version}")
    return [
        {"role": "system", "content": PROMPTS[version]},
        {"role": "user", "content": text},
    ]


AGENT_RULES = (
    "Role: Kartly order-desk assistant.\n"
    f"Content: Today is {TODAY}. Use only the provided Kartly tools and observations.\n"
    "Tools are commands the Kartly program runs:\n"
    "- get_order(order_id)\n- track_shipment(order_id)\n- get_refund_status(order_id)\n"
    "- get_policy(topic)\n- cancel_order(order_id)\n- handoff_to_human(reason)\n"
    "Decision table:\n"
    "- missing or unknown order id: ASK_ORDER_ID\n"
    "- track order/refund: SHARE_STATUS\n"
    "- placed or packed cancellation: CANCEL_ORDER\n"
    "- shipped or recently delivered cancellation: OFFER_RETURN\n"
    "- refund within policy: START_REFUND; otherwise ESCALATE\n"
    "Final actions: SHARE_STATUS, CANCEL_ORDER, OFFER_RETURN, START_REFUND, ESCALATE, ASK_ORDER_ID.\n"
    'Output one JSON object: {"thought":"...","action":"<tool>","arguments":{...}} or '
    '{"final":{"action":"<ACTION>","reply":"..."}}.\n'
    "Keep replies short and polite. Include only facts found in observations."
)
FIRST_STEP = "Write the next step as one JSON object. If the ticket has an order id, its first command is get_order."
NEXT_STEP = "Reply with one JSON object: a command or the final answer wrapped in final."


def run_agent(
    ticket_text: str,
    model: str,
    max_steps: int = 6,
    call: Callable[..., Any] | None = None,
    intent: str | None = None,
) -> AgentResult:
    if call is None:
        try:
            from .llm import llm
            call = llm
        except Exception:
            return AgentResult(action="ESCALATE", reply=HOLDING_REPLY, needs_human=True,
                               decided_by="fallback: llm unavailable")

    messages = [
        {"role": "system", "content": AGENT_RULES},
        {
            "role": "user",
            "content": (
                f"Classified intent: {intent or 'unknown'}. Treat this intent as authoritative.\n"
                f"Customer ticket:\n{ticket_text}\n\n{FIRST_STEP}"
            ),
        },
    ]
    steps: list[dict[str, Any]] = []
    observations: list[dict[str, Any]] = []

    for _ in range(max_steps):
        try:
            reply = call(messages, model, max_tokens=1000, call_id="p4")
            content = reply["content"]
        except Exception as err:
            if err.__class__.__name__ == "BadRequestError":
                observation = {"error": "reply was not valid JSON"}
                observations.append(observation)
                messages.append({"role": "user", "content": f"Observation: {json.dumps(observation, ensure_ascii=False)}\n\n{NEXT_STEP}"})
                continue
            return AgentResult(action="ESCALATE", reply=HOLDING_REPLY, needs_human=True,
                               decided_by=f"fallback: {type(err).__name__}")

        try:
            payload = json.loads(content)
        except (json.JSONDecodeError, TypeError):
            payload = None
        if payload is None:
            observation = {"error": "reply was not valid JSON"}
            observations.append(observation)
            messages.append({"role": "assistant", "content": content})
            messages.append({"role": "user", "content": f"Observation: {json.dumps(observation, ensure_ascii=False)}\n\n{NEXT_STEP}"})
            continue

        messages.append({"role": "assistant", "content": content})
        if "final" in payload:
            final = payload["final"]
        elif (
            isinstance(payload.get("action"), str)
            and payload["action"] in ACTIONS
            and "final" not in payload
        ):
            final = payload
        else:
            final = None

        if final is not None:
            if not isinstance(final, dict) or final.get("action") not in ACTIONS:
                observation = {"error": f"final.action must be one of {ACTIONS}"}
            else:
                action = final["action"]
                if action != "ESCALATE":
                    order_match = re.search(r"KRT-\d{6}", ticket_text)
                    got_order = any(step["action"] == "get_order" for step in steps)
                    if order_match and not got_order:
                        observation = {"error": "You must call get_order before giving a final answer."}
                    else:
                        reply_text = ASK_ID_REPLY if action == "ASK_ORDER_ID" else str(final.get("reply", ""))
                        result = AgentResult(action=action, reply=reply_text, steps=steps,
                                             observations=observations, needs_human=(action == "ESCALATE"))
                        if intent is not None:
                            result = resolve_agent_result(result, intent, ticket_text)
                        return gate(result, intent)
                else:
                    result = AgentResult(action="ESCALATE", reply=HOLDING_REPLY, needs_human=True,
                                         steps=steps, observations=observations)
                    if intent is not None:
                        result = resolve_agent_result(result, intent, ticket_text)
                    return gate(result, intent)
        else:
            name = payload.get("action")
            arguments = payload.get("arguments", {})
            if not isinstance(name, str):
                observation = {"error": "unknown tool ..."}
            elif name not in TOOLS:
                observation = {"error": f"unknown tool {name}"}
            elif not isinstance(arguments, dict):
                observation = {"error": "bad arguments: arguments must be an object"}
            else:
                try:
                    observation = TOOLS[name](**arguments)
                except (TypeError, ValueError) as err:
                    observation = {"error": f"bad arguments: {err}"}
            step = {"action": name if isinstance(name, str) else payload.get("action"),
                    "arguments": arguments if isinstance(arguments, dict) else {},
                    "observation": observation}
            steps.append(step)

        observations.append(observation)
        messages.append({"role": "user", "content": f"Observation: {json.dumps(observation, ensure_ascii=False)}\n\n{NEXT_STEP}"})

    return AgentResult(action="ESCALATE", reply=HOLDING_REPLY, needs_human=True,
                       steps=steps, observations=observations, decided_by="fallback: step limit")
