import json
import unittest

from ticket_sense.config import TicketSenseSettings
from ticket_sense.constants import LARGE, SMALL
from ticket_sense.services import TicketSenseService


class TicketSenseServiceTests(unittest.TestCase):
    def test_defaults_follow_the_current_notebook_selection(self) -> None:
        settings = TicketSenseSettings()

        self.assertEqual(settings.classifier_model, SMALL)
        self.assertEqual(settings.agent_model, LARGE)

    def test_service_composes_classifier_and_agent_with_injected_model(self) -> None:
        calls: list[tuple[str, str]] = []

        def model_call(messages, model, **kwargs):
            del kwargs
            calls.append((messages[0]["content"], model))
            if "You classify Kartly" in messages[0]["content"]:
                content = {
                    "intent": "track_order",
                    "confidence": "high",
                    "summary": "Track an order",
                }
            else:
                content = {"final": {"action": "ASK_ORDER_ID", "reply": "Please share the order id."}}
            return {"content": json.dumps(content)}

        settings = TicketSenseSettings(
            classifier_prompt_version="v2-fewshot",
            classifier_model="classifier-test",
            agent_model="agent-test",
        )
        service = TicketSenseService(call=model_call, settings=settings)

        decision = service.handle("Where is my order?")

        self.assertEqual(decision.intent, "track_order")
        self.assertEqual(decision.action, "ASK_ORDER_ID")
        self.assertFalse(decision.needs_human)
        self.assertEqual([model for _, model in calls], ["classifier-test", "agent-test"])


if __name__ == "__main__":
    unittest.main()
