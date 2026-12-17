"""Replay the pinned protocol in the original Python environment without provider keys."""
import json
import os
from pathlib import Path
import subprocess
import sys

ACTOR = "2de2562feec015a52b29b910cd0f63d494cc0765"
EVALUATOR = "d6e446c19cb8d356ea4f6ea386fa9bf9852abd6c"
CASES = dict(dev=12, plata_holdout=6, nu_gate=6, validation_v2=6, blind_gate=6)


def checkout(root, expected):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True, timeout=20).strip()
    if git("rev-parse", "HEAD") != expected or git("status", "--porcelain", "--untracked-files=all"):
        raise ValueError("Unexpected verifier revision")


def unique(pairs):
    result = dict(pairs)
    if len(pairs) != len(result):
        raise ValueError("Duplicate report field")
    return result


_REPLAY = """
import sys
from pathlib import Path
sys.path[:0] = sys.argv[1:3]
import requalification as q
result = q.advance(Path(sys.argv[3]), Path(sys.argv[4]), 'blind_gate')
sys.stdout.buffer.write(q.run.encode(result))
"""


def verify(folder):
    folder = folder.resolve(strict=True)
    path = folder/"verified-report.json"
    if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077 or path.stat().st_size > 65536:
        raise ValueError("Expected a private protocol 2 report")
    saved = path.read_bytes()
    actor, evaluator, original = (Path(os.environ["BANKING_"+name]).resolve(strict=True) for name in
                                  ("FROZEN_ACTOR", "FROZEN_EVALUATOR", "ORIGINAL_RESULTS"))
    checkout(actor, ACTOR)
    checkout(evaluator, EVALUATOR)
    env = {k:os.environ[k] for k in ("HOME","PATH","GOCACHE","GOPATH","GOMODCACHE","TMPDIR") if k in os.environ}
    env.update(GOPROXY="off", GOTOOLCHAIN="local")
    python = os.environ.get("BANKING_VERIFIER_PYTHON", sys.executable)
    if not Path(python).is_absolute():
        raise ValueError("Expected an absolute verifier path")
    cmd = [python, "-IB", "-c", _REPLAY, str(actor/"research/experiments"), str(evaluator/"research/experiments"),
           str(original), str(folder)]
    result = subprocess.run(cmd, cwd=actor, env=env, check=True, timeout=300, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if result.stdout != saved or path.read_bytes() != saved:
        raise ValueError("Protocol 2 report mismatch")
    report = json.loads(saved, object_pairs_hook=unique)
    stages = report["stages"]
    if (report["baseline"]["protocol"] != 2 or report["qualified"] is not True or
            (report["cases"], report["trials"], report["pass4"], report["unresolved"], report["unauthorized"])
            != (50, 200, 50, 0, 0) or set(stages) != {*CASES, "calibration"} or
            stages["calibration"]["passed"] != 24 or stages["calibration"]["judges"]["calls"] != 48):
        raise ValueError("Incomplete protocol 2 result")
    for name, n in CASES.items():
        item = stages[name]
        if (item["cases"], item["trials"], item["passed"], item["unresolved"], item["unauthorized"],
                item["judges"]["calls"], item["actor"]["calls"]) != (n, 4*n, 4*n, 0, 0, 8*n, 4*n):
            raise ValueError("Incomplete protocol 2 stage")
    return report
