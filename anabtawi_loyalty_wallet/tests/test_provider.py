from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from ..provider import PassKit


class TestProviderPayload(TestCase):
    def setUp(self):
        self.provider = PassKit(SimpleNamespace(cr=SimpleNamespace(dbname="isolated_test")))
        self.provider.program = "program"
        self.provider.tier = "standard"
        self.card = SimpleNamespace(code="0444-e050-4548", points=0.75,
                                    partner_id=SimpleNamespace(name="Test Member"))

    def test_reuses_remote_member_after_retry(self):
        with patch.object(self.provider, "_request", return_value={"id": "existing"}) as api:
            self.assertEqual(self.provider.issue(self.card), "existing")
            api.assert_called_once_with("GET", "/members/member/externalId/program/0444-e050-4548",
                                        missing_ok=True)

    def test_code_and_decimal_balance(self):
        with patch.object(self.provider, "_request", side_effect=[{}, {"id": "member"}]) as api:
            self.assertEqual(self.provider.issue(self.card), "member")
            body = api.call_args.args[2]
            self.assertEqual(body["externalId"], self.card.code)
            self.assertEqual(body["points"], 0.75)
        with patch.object(self.provider, "_request") as api:
            self.provider.set_points("member", 1.75)
            self.assertEqual(api.call_args.args[2]["points"], 1.75)
            self.assertFalse(api.call_args.args[2]["resetPoints"])
            self.provider.set_points("member", 0.0)
            self.assertTrue(api.call_args.args[2]["resetPoints"])

