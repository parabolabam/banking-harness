import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from bridge import offline


class BridgeTests(unittest.TestCase):
    def test_real_step_scores_only_the_first_hit(self):
        root = Path(__file__).resolve().parents[3]
        cases = [
            {"id": "a", "query": "Solicitud de tarjeta con INE", "relevant": ["solicitud-tarjeta"]},
            {"id": "b", "query": "Solicitud de tarjeta con INE", "relevant": ["residencia-extranjera"]},
            {"id": "c", "query": "zzznomatch", "relevant": ["solicitud-tarjeta"]},
        ]
        # A leaked provider key or partial Langfuse configuration prevents local startup.
        with patch.dict(os.environ, {"HARNESS_API_KEY": "sentinel",
                                    "LANGFUSE_PUBLIC_KEY": "sentinel",
                                    "HARNESS_ENDPOINT": "https://example.invalid"}):
            with offline(root, cases) as run:
                yes, no, empty = [run(case, seed=5) for case in cases]
                repeat = run(cases[0], seed=6)
                bad = run(dict(cases[0], relevant=["unknown"]), seed=7)

        self.assertEqual([r["status"] for r in (yes, no, empty, repeat, bad)],
                         ["pass", "fail", "fail", "pass", "invalid"])
        self.assertEqual(yes["diagnostic"]["top_id"], "solicitud-tarjeta")
        self.assertEqual(yes["trajectory"], no["trajectory"])
        self.assertEqual(yes["trajectory"], repeat["trajectory"])
        self.assertEqual(empty["trajectory"][0]["ranked"], [])
        self.assertEqual(yes["cost"], 0)
        self.assertGreater(yes["latency_ms"], 0)
        self.assertNotIn("sentinel", json.dumps(yes))
