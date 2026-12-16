"""Public link discovery and offline evidence controls. No hosted inference."""
import argparse
import csv
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unicodedata
from urllib.parse import urlsplit
from xml.etree import ElementTree

import grounding

HERE = Path(__file__).resolve().parent
DATA = HERE / "datasets/public_bank"
# Local XML alias, country, origin, section filter, sitemap path.
SITES = [
    ("mxban", "MX", "www.banamex.com", r"/centro-de-ayuda/", "sitemap.xml"),
    ("mxbb", "MX", "www.bbva.mx", r"/(?:personas/centro-de-ayuda|educacion-financiera/(?:creditos|ahorro|banca-digital|empresa))/", "sitemap.xml"),
    ("mxsc", "MX", "www.scotiabank.com.mx", r"/glosario-financiero/", "sitemap.xml"),
    ("bancol", "CO", "www.bancolombia.com", r"/centro-de-ayuda/preguntas-frecuentes/", "sitemap-centro-de-ayuda.xml"),
    ("map", "US", "www.consumerfinance.gov", r"/ask-cfpb/.+-en-\d+/$", "sitemap.xml"),
    ("occ", "US", "www.helpwithmybank.gov", r"/help-topics/(?!.*(?:index|message-from-director)).+\.html$", "sitemap.xml"),
    ("help", "US", "www.capitalone.com", r"/help-center/.+/.+", "help-center/sitemap.xml"),
    ("chase", "US", "www.chase.com", r"/(?:es/)?(?:digital/customer-service|business/support|personal/(?:banking|mortgage|auto)/education|personal/credit-cards/education/(?:credit-score|interest-apr|basics|credit-card-security))/", "sitemap.xml"),
    ("aus", "AU", "www.commbank.com.au", r"/support/", "sitemap.xml"),
    ("anz", "AU", "www.anz.com.au", r"/(?:support|security)/", "sitemap.xml"),
    ("td", "CA", "www.td.com", r"/ca/en/personal-banking/(?:advice|how-to|ways-to-bank)/", "sitemap-main.xml"),
]
TOPICS = {
    "fraud": "fraud|estafa|phish|scam|robo|theft|suplant|security|identity|seguridad|bloque",
    "disputes": "reclam|aclaracion|disput|chargeback|devolucion|complaint|refund|no-reconoc",
    "mortgage": "hipotec|mortgage|home-loan|vivienda|foreclos|escrow",
    "auto": "automotriz|auto-loan|/auto/|carro|vehicle|vehicul|car-loan",
    "debt": "debt|deuda|cobranza|collection|bankrupt|mora-|hardship",
    "reporting": "credit-(?:score|report|history)|historial|buro-de-credito|data-credito|puntaje",
    "cash": "cajero|withdraw|/atm|retiro|cash-|cheque|check-",
    "remittance": "remittance|remesa|giro|international|internacional|wire-transfer",
    "payments": "transfer|spei|payment|pago|debit|domicilia|deposito|zelle|payid",
    "cards": "card|tarjeta|cashback|cvv",
    "loans": "credito|prestamo|loan|credit-|financiamiento",
    "business": "business|empresa|pyme|comercio",
    "savings": "ahorro|inversi|bolsillo|invest|saving|retir|afore|pension",
    "accounts": "cuenta|account|checking|nomina|balance|saldo|deposit",
    "access": "online|digital|mobile|app-|clave|nip-|contrase|login|password",
}


def key(url):
    return url.replace("www.chase.com/es/", "www.chase.com/").rstrip("/")


def editorial_match(alias, path):
    # Category names alone also match articles about travel and vehicle maintenance.
    if (alias == "chase" and "/education/" in path) or (alias == "mxbb" and "/educacion-financiera/" in path) or (
            alias == "td" and "/advice/" in path):
        slug = path.rstrip("/").split("/")[-1]
        return bool(re.search(
            r"bank|credit|debit|mortgage|loan|borrow|pay(?:ment|off|day)|card|apr-|escrow|lender|"
            r"refinanc|interest|deposit|overdraft|check(?:ing)?-|fraud|scam|debt|transfer|account|"
            r"remittance|saving|invest|transaction|withdraw|wire-|deuda|cr[eé]dito|t[dc]c-|bbva|"
            r"financia|inter[eé]s|tarjeta|ahorr|banc|nomina|hipotec|inver|bolsa|prestamo|pago|"
            r"transferencia|cuenta|retiro|cajero|comisi[oó]n|spei|clabe|seguro|fraude|deposito", slug, re.I))
    return True


def catalog(folder):
    entries = {}
    for alias, country, host, pattern, sitemap in SITES:
        root = ElementTree.parse(folder / (alias + ".xml"))
        for loc in root.findall(".//{*}url/{*}loc"):
            url = (loc.text or "").strip()
            u = urlsplit(url)
            if (u.netloc != host or u.scheme != "https" or u.query or u.fragment
                    or not re.match(pattern, u.path) or re.search(r"%23|/!ut/|/index\.|\.pdf$", u.path, re.I)):
                continue
            if not editorial_match(alias, u.path):
                continue
            topic = next((t for t, pat in TOPICS.items() if re.search(pat, u.path, re.I)), "other")
            if key(url) not in entries or u.path.startswith("/es/"):
                entries[key(url)] = (country, topic, url)
    return sorted(entries.values())


def index():
    with (DATA / "links.csv").open() as stream:
        return list(csv.DictReader(stream))


def load():
    return tuple(json.loads((DATA / name).read_bytes()) for name in ("docs.json", "cases.json"))


def validate(docs, cases):
    by_id = {d["id"]: d for d in docs}
    if not docs or not cases or len(by_id) != len(docs) or any(
            not d["url"].startswith("https://") or not d["text"].strip() for d in docs):
        raise ValueError("Missing or duplicate source")
    if len({c["id"] for c in cases}) != len(cases) or len({c["query"] for c in cases}) != len(cases):
        raise ValueError("Duplicate scenario")
    for c in cases:
        if (not c["relevant"] or any(k not in by_id or by_id[k]["country"] != c["country"] for k in c["relevant"])
                or set(c["choices"]) != set("ABC") or len(set(c["choices"].values())) != 3
                or c["answer"] not in c["choices"]):
            raise ValueError(c["id"])


def request(c):
    return {k: c[k] for k in ("country", "query", "choices")}


def grade(c, answer, searches):
    return bool(re.fullmatch(r"[ABC](?:\s+\[[a-z0-9-]+\])+", answer)
                and answer[0] == c["answer"] and answer.count("[") == len(c["relevant"])
                and grounding.check(answer, c["relevant"], searches))


def retrieve(cases, path):
    result = subprocess.run(["go", "run", "-mod=readonly", HERE / "replay.go", DATA / "docs.json",
                             "10", path], cwd=HERE.parents[1] / "core",
                            capture_output=True, text=True, timeout=120)
    lines = result.stdout.splitlines()
    if result.returncode not in (0, 1) or len(lines) != len(cases):
        raise RuntimeError(result.stderr)
    ranked = {}
    for line, case in zip(lines, cases, strict=True):
        case_id, _, hits = line.split(" ", 2)
        if case_id != case["id"]:
            raise ValueError("Unmatched retrieval row")
        ranked[case_id] = hits.strip("[]").split()
    return ranked


def words(text):
    folded = unicodedata.normalize("NFC", text).lower().translate(
        str.maketrans("áéíóúü", "aeiouu"))
    return re.findall(r"[^\W_]+", folded)


def expand(query, vocabulary):
    """Include corpus variants sharing a five-letter prefix, preserving exact terms."""
    tokens = set(words(query))
    roots = {w[:5] for w in tokens if len(w) >= 5 and w.isalpha()}
    variants = sorted(w for w in vocabulary - tokens if w[:5] in roots)
    return " ".join([query, *variants])


def expanded_retrieval(docs, cases):
    vocabulary = {w for d in docs for w in words(d["title"] + " " + d["text"])}
    # Keep labels outside query construction. replay.go also checks coverage after ranking.
    queries = [dict(id=c["id"], query=expand(c["query"], vocabulary), relevant=c["relevant"])
               for c in cases]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "queries.json"
        path.write_text(json.dumps(queries))
        return retrieve(queries, path)


def audit(*, baseline=False):
    docs, cases = load()
    validate(docs, cases)
    ranked = retrieve(cases, DATA / "cases.json") if baseline else expanded_retrieval(docs, cases)
    misses = {k: [] for k in (1, 3, 5, 10)}
    for case_id, case in zip(ranked, cases, strict=True):
        for k in misses:
            if not set(case["relevant"]) <= set(ranked[case_id][:k]):
                misses[k].append(case_id)
    return dict(discovery_links=len(index()), documents=len(docs), cases=len(cases),
                covered={k: len(cases)-len(v) for k, v in misses.items()}, misses=misses)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", action="store_true", help="Replay raw queries without expansion")
    parser.add_argument("--maps", type=Path, help="Read local sitemap XML files and emit discovery CSV")
    args = parser.parse_args()
    if args.maps:
        import sys
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(["country", "topic", "url"])
        writer.writerows(catalog(args.maps))
    else:
        print(json.dumps(audit(baseline=args.baseline), indent=2))
