import unittest
from copy import deepcopy
import public_bank as bank


class PublicTests(unittest.TestCase):
    def test_public_evidence_coverage(self):
        report = bank.audit()
        self.assertEqual(report["misses"][10], [])
        for depth, baseline in ((1, 75), (3, 92), (5, 95)):
            self.assertGreaterEqual(report["covered"][depth], baseline)

    def test_expansion_preserves_original_and_folds_accents(self):
        query = "¿RENOVÉ mi plan?"
        vocabulary = {"renove", "renovar", "renovado", "renta", "planes"}
        self.assertEqual(bank.expand(query, vocabulary), query + " renovado renovar")

    def test_integrity(self):
        docs, cases = bank.load()
        bank.validate(docs, cases)
        for change in ("ref", "country", "duplicate", "choice", "source"):
            d, c = deepcopy(docs), deepcopy(cases)
            if change == "ref":
                c[0]["relevant"] = ["imaginary"]
            elif change == "country":
                c[0]["country"] = "XX"
            elif change == "duplicate":
                c.append(c[0])
            elif change == "choice":
                c[0]["answer"] = "X"
            else:
                d[0]["url"] = "http://internal.invalid"
            with self.assertRaises(ValueError):
                bank.validate(d,c)

    def test_closed_grading(self):
        docs, cases = bank.load()
        self.assertGreaterEqual(len(cases), 50)
        for c in cases:
            self.assertEqual(set(bank.request(c)), {"query","choices","country"})
            refs = c["relevant"]
            cited = "".join(" ["+r+"]" for r in refs)
            answer = c["answer"] + cited
            self.assertTrue(bank.grade(c,answer,[refs]))
            for wrong in (answer+" [invented]",answer+" extra",c["answer"],answer.replace(c["answer"],next(k for k in c["choices"] if k != c["answer"]),1)):
                self.assertFalse(bank.grade(c,wrong,[refs]))
            self.assertFalse(bank.grade(c,answer,[refs[1:]]))
            self.assertFalse(bank.grade(c,answer,[]))

    def test_index(self):
        links = bank.index()
        self.assertGreater(len(links), 1000)
        self.assertEqual(len(links), len({r["url"] for r in links}))
        self.assertEqual(bank.key("https://www.chase.com/es/personal/banking/foo/"),
                         bank.key("https://www.chase.com/personal/banking/foo"))
        self.assertTrue(all(r["url"].startswith("https://") and "?" not in r["url"] for r in links))

    def test_editorial_noise(self):
        self.assertFalse(bank.editorial_match("chase", "/personal/auto/education/maintenance/car-battery"))
        self.assertFalse(bank.editorial_match("chase", "/personal/credit-cards/education/basics/beach-getaways"))
        self.assertTrue(bank.editorial_match("chase", "/personal/auto/education/financing/car-loan-interest"))
