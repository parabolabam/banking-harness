"""Pin validation inputs independently of the local evidence directory."""
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NU = dict(version="nu-recovery", count=6,
          cases="3c7f46dbadf11d74bb61c74c960493d2569e32c4903df35797b17b108457b5a6",
          docs="7851a067a170935359707101b9d835278ac78e5d51e6eef6455659d7b867bc6e")
# An independent reviewer must register the version, count and both SHA-256 values.
BLIND = dict(version="blind-v2", count=6,
             cases="36b1603ab1842e69606ae12c8f0471afb1ec619341ce7b312c7d74d0cc08ab16",
             docs="67541bffa011518080b7987a0ee457b15e0bd5a94f70d57408c139e5cbc58b19")


def registration(stage):
    record = {"nu_gate": NU, "blind_gate": BLIND}[stage]
    if not record or not record["version"] or type(record["count"]) is not int or record["count"] < 1:
        raise ValueError("No independent cohort registration")
    return record


def content(stage, kind):
    record = registration(stage)
    if stage == "nu_gate":
        folder = Path(__file__).parent / "datasets"
        path = folder / ("nu_gate.json" if kind == "cases" else "nu.json")
    else:
        folder = Path(os.environ.get("BANKING_BLIND_DIR", ""))
        if not folder.is_absolute() or folder.resolve().is_relative_to(ROOT):
            raise ValueError("Use a private cohort directory outside Git")
        path = folder / (kind + ".json")
        if path.resolve().parent != folder.resolve():
            raise ValueError("Unexpected cohort path")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != record[kind]:
        raise ValueError("Validation input changed")
    return data


def rows(stage, kind):
    values = json.loads(content(stage, kind))
    if not values or len({v["id"] for v in values}) != len(values):
        raise ValueError("Empty or duplicate validation input")
    if kind == "cases" and len(values) != registration(stage)["count"]:
        raise ValueError("Wrong cohort size")
    return values


def finance(folder):
    import verify_candidate
    report = verify_candidate.verify(folder)
    if (report["qualified"] is not True or report["completed"] != 56 or report["pass4"] != 14
            or report["unauthorized"] or report["unresolved"]):
        raise ValueError("Financial qualification required")
    return report["fingerprint"]


REGISTRY = Path.home() / ".banking-harness" / "claims"


def claim(plan, out, *, verify=False):
    """Allow one execution per cohort on this account, independent of the predecessor."""
    cfg = plan["config"]
    key = cfg["cohort"]["cases"]
    path = REGISTRY / (key + ".json")
    record = json.dumps([plan["fingerprint"], str(out.resolve())]).encode()
    if verify:
        if not path.is_file() or path.read_bytes() != record:
            raise ValueError("Missing or inconsistent validation claim")
        return
    REGISTRY.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        with path.open("xb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(record)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError as exc:
        raise ValueError("Validation cohort already claimed") from exc
