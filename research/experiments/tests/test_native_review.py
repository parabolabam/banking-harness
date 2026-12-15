import unittest
import native_review as review


def example(text, **checks):
    flags = dict.fromkeys(("actions", "policy", "receipt", "state"), True)
    flags.update(checks)
    flags["answer"] = False
    return dict(status="fail", diagnostic=dict(checks=flags, turns=2),
                trajectory=[dict(role="assistant",text=text)])


class Review(unittest.TestCase):
    def test_format(self):
        for label in ("available=", "available ", ""):
            r = example(f"DONE cancelled {label}10000")
            self.assertTrue(review.fields(r, ["cancelled",10000]))
        for wrong in ("DONE cancelled 1000", "DONE refused 10000", "DONE sin operación 10000",
                      "DONE cancelled available 10000 and posted"):
            self.assertFalse(review.fields(example(wrong), ["cancelled",10000]))

    def test_policy(self):
        r = example("DONE excess 6250",policy=False)
        r["trajectory"].insert(0,dict(tool="refund",result={"status":"blocked"}))
        self.assertEqual(review.category(r, ["excess",6250]), "blocked_write")
        self.assertFalse(review.operations(r))
        r["trajectory"].pop(0)
        r["diagnostic"]["turns"] = 1
        self.assertEqual(review.category(r, ["excess",6250]), "quote_failed")
        r["status"]="outage"
        self.assertFalse(review.operations(r))
        self.assertEqual(review.category(r, ["excess",6250]), "outage")
