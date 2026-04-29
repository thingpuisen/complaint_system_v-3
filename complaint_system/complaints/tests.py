from django.test import TestCase

from .ai_routing import _extract_json_object


class AiRoutingParsingTests(TestCase):
    def test_extracts_plain_json(self):
        data = _extract_json_object('{"department":"power","confidence":0.9,"rationale":"Power outage"}')
        self.assertEqual(data["department"], "power")

    def test_extracts_fenced_json(self):
        data = _extract_json_object(
            "Here you go:\n```json\n{\"department\":\"works\",\"confidence\":0.6,\"rationale\":\"Road damage\"}\n```\n"
        )
        self.assertEqual(data["department"], "works")

    def test_returns_none_when_no_json(self):
        self.assertIsNone(_extract_json_object("no structured output"))
