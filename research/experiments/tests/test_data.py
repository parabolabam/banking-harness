"""Validate the local development snapshot and deterministic grading controls."""
import json
import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1] / "datasets"
RETRIEVAL = HERE.parents[1] / "retrieval"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def matches(case, answer):
    return all(re.search(p, answer, re.I) for p in case["required"]) and not any(
        re.search(p, answer, re.I) for p in case["forbidden"]
    )


class SnapshotTest(unittest.TestCase):
    def test_splits_and_patterns(self):
        ids, families, urls = set(), set(), set()
        queries = {r["query"].casefold() for r in read(RETRIEVAL / "queries.json")}
        for split, count in (("plata_train", 12), ("plata_dev", 6), ("plata_holdout", 6), ("nu_gate", 6)):
            rows = read(HERE / (split + ".json"))
            docs = read(HERE / "nu.json" if split == "nu_gate" else RETRIEVAL / "plata.json")
            index = {d["id"]: d for d in docs}
            self.assertEqual(len(docs), len(index))
            self.assertEqual(len(rows), count)
            topics = {r["family"] for r in rows}
            allowed = set(read(HERE / "corpora.json")[split])
            self.assertTrue({key for r in rows for key in r["relevant"]} <= allowed)
            sources = {index[key]["url"] for key in allowed}
            self.assertFalse(topics & families or sources & urls)
            families.update(topics)
            urls.update(sources)
            for row in rows:
                with self.subTest(case=row["id"]):
                    self.assertNotIn(row["id"], ids)
                    ids.add(row["id"])
                    self.assertNotIn(row["query"].casefold(), queries)
                    queries.add(row["query"].casefold())
                    self.assertTrue(row["relevant"] and row["required"] and row["forbidden"])
                    evidence = " ".join(index[key]["text"] for key in row["relevant"])
                    self.assertTrue(matches(row, evidence))
                    self.assertFalse(matches(row, "No encuentro información suficiente."))

    def test_contradictions(self):
        for split, idx, positive, wrong in (
            ("plata_train", 8, "PUE en pesos mexicanos para PFAE.", " Permite dólares."),
            ("plata_dev", 2, "Teléfono y app a cualquier hora.", " Solo en horario laboral."),
            ("plata_holdout", 1, "Consulta la ficha de billetes en MXN.", " También entrega dólares."),
            ("nu_gate", 1, "Saldo cero y el lápiz.", " También con cualquier saldo."),
        ):
            case = read(HERE / (split + ".json"))[idx]
            self.assertTrue(matches(case, positive))
            self.assertFalse(matches(case, positive + wrong))
