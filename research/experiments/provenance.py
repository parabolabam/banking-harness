"""Freeze public experiment inputs. Credentials belong outside experiment files."""

import hashlib
from importlib import metadata
import json
from pathlib import Path
import os
import platform
import sqlite3
import subprocess


def _digest(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


# Only omit explicitly transient fields. In particular max_tokens affects the run.
_TRANSIENT = {"api_key", "password", "access_token", "secret", "timestamp", "started_at"}


def _public(value):
    if isinstance(value, dict):
        return {k: _public(v) for k, v in value.items() if k.lower() not in _TRANSIENT}
    if isinstance(value, list):
        return [_public(v) for v in value]
    return value


def environment(root: Path) -> dict:
    """Record the same revision and runtime for each experiment stage."""
    root = root.resolve(strict=True)

    def run(*args):
        return subprocess.check_output(args, cwd=root, text=True, timeout=30,
                                       env={k: v for k, v in os.environ.items() if k not in ("OPENAI_API_KEY", "OPENROUTER_API_KEY")}).strip()

    return {
        "git": {
            "head": run("git", "rev-parse", "HEAD"),
            "tree": run("git", "rev-parse", "HEAD^{tree}"),
            "dirty": bool(run("git", "status", "--porcelain", "--untracked-files=all")),
        },
        "runtime": {
            "python": platform.python_version(),
            "go": run("go", "env", "GOVERSION"),
            "sqlite": sqlite3.sqlite_version,
            "os": platform.system(),
            "arch": platform.machine(),
            "dependencies": sorted(f"{d.name}=={d.version}" for d in metadata.distributions()),
        },
    }


def freeze(root: Path, files: list[Path], config: dict, seed: int) -> dict:
    """Fingerprint a clean checkout, named input files and dependency versions."""
    root = root.resolve(strict=True)

    identity = environment(root)
    if identity["git"]["dirty"]:
        raise ValueError("dirty checkout: commit or remove local changes before evaluation")

    digests = {}
    for path in files:
        source = (root / path).resolve(strict=True)
        relative = source.relative_to(root).as_posix()
        with source.open("rb") as data:
            digests[relative] = hashlib.file_digest(data, "sha256").hexdigest()

    record = {
        **identity,
        "files": digests,
        "config_sha256": _digest(_public(config)),
        "seed": seed,
    }
    return {**record, "fingerprint": _digest(record)}


def trial_seed(fingerprint: str, scenario: str, repetition: int) -> int:
    """Derive a portable nonnegative signed-32-bit seed independent of run order."""
    return int(_digest([fingerprint, scenario, repetition])[:8], 16) & 0x7FFFFFFF
