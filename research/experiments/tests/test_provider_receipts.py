"""Use independent provider fixtures without a network connection."""
from decimal import Decimal
import unittest
from unittest.mock import patch

import provider_receipts as receipts


class Provider(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ", OPENROUTER_API_KEY="fixture"))
        self.connect = self.enterContext(patch("http.client.HTTPSConnection"))
        self.client = self.connect.return_value
        self.response = self.client.getresponse.return_value
        self.response.status = 200
        self.call = dict(provider="Vendor", resolved_model="vendor/model", input_tokens=5,
                         output_tokens=2, cost_usd="0.00000125", cost_microusd=2)
        self.receipt = dict(id="gen-1", provider_name="Vendor", model="vendor/model",
                            native_tokens_prompt=5, native_tokens_completion=2,
                            total_cost=Decimal("0.00000125"), cancelled=False, is_byok=False)

    def test_credit_rounds_down(self):
        self.response.read.return_value = b'{"data":{"total_credits":5,"total_usage":1.0000001}}'
        self.assertEqual(receipts.credits(), 3999999)
        self.connect.assert_called_once_with("openrouter.ai", timeout=20)
        self.assertEqual(self.client.request.call_args.args, ("GET", "/api/v1/credits"))
        self.assertEqual(self.client.request.call_args.kwargs["headers"]["Authorization"], "Bearer fixture")
        self.client.close.assert_called_once()
        self.response.read.assert_called_once_with(1048577)

    def test_generation(self):
        self.response.read.return_value = b'{"data":{"id":"gen-1","total_cost":0.00000125}}'
        result = receipts.generation("gen-1")
        self.assertEqual(result, dict(id="gen-1", total_cost=Decimal("0.00000125")))
        self.assertEqual(self.client.request.call_args.args, ("GET", "/api/v1/generation?id=gen-1"))
        with self.assertRaises(ValueError):
            receipts.generation("gen-2")

    def test_invalid_id_and_missing_key(self):
        for value in ("gen-1&other=2", "../", "", None, "a"*300, "a\n"):
            with self.assertRaises(ValueError):
                receipts.generation(value)
        with patch.dict("os.environ", OPENROUTER_API_KEY=""), self.assertRaises(ValueError):
            receipts.credits()
        self.connect.assert_not_called()

    def test_response_errors(self):
        for data in (b'{"data":{"total_credits":3,"total_usage":true}}',
                     b'{"data":{"total_credits":3,"total_usage":0,"total_usage":1}}',
                     b'{"data":{"total_credits":3,"total_usage":-1}}',
                     b'{"data":{"total_credits":3,"total_usage":NaN}}',
                     b'{"data":{"total_credits":1e500,"total_usage":0}}',
                     b'{"data":{"total_credits":"3","total_usage":0}}',
                     b'{"data":{}}', b'fixture', b' ' * 1048577):
            self.response.read.return_value = data
            with self.assertRaises(ValueError) as exc:
                receipts.credits()
            self.assertNotIn("fixture", str(exc.exception))

    def test_no_redirect_or_sensitive_error(self):
        self.response.status = 302
        with self.assertRaises(ValueError):
            receipts.credits()
        self.client.request.assert_called_once()
        self.response.read.assert_not_called()
        self.client.request.side_effect = TimeoutError("fixture")
        with self.assertRaises(ValueError) as exc:
            receipts.credits()
        self.assertNotIn("fixture", str(exc.exception))

    def test_validate(self):
        self.assertIs(receipts.validate("gen-1", self.call, self.receipt), True)
        for field in self.receipt:
            with self.subTest(field=field), self.assertRaises(ValueError):
                receipts.validate("gen-1", self.call, dict(self.receipt, **{field: None}))
        for bad in (dict(model="wrong"), dict(id="gen-2"), dict(provider_name="other"),
                    dict(native_tokens_prompt=6), dict(native_tokens_completion=2.0),
                    dict(total_cost=Decimal("0.00000126")), dict(cancelled=0), dict(is_byok=True)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                receipts.validate("gen-1", self.call, {**self.receipt, **bad})
        for bad in (dict(generation_id="gen-2"), dict(cost_microusd=1), dict(cost_usd="NaN"),
                    dict(input_tokens=5.0), dict(output_tokens=3)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                receipts.validate("gen-1", {**self.call, **bad}, self.receipt)
