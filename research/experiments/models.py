"""Verified, local CPU inference. No downloads or provider credentials."""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import time
import tomllib
from contextlib import contextmanager

RUNTIME_SHA256 = "d308fa2310fb3dbbb01b2eab8fcbfcd3302d8fa1440b0a0754f84c602e01c059"
SNAPSHOTS = {
    "0.5": ("9217f5db79a29953eb74d5343926648285ec7e67",
            "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"),
    "1.5": ("91cad51170dc346986eccefdc2dd33a9da36ead9",
            "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"),
}
CONFIG = Path(__file__).resolve().parent / "configs/plata.toml"
SETTINGS = tomllib.loads(CONFIG.read_text())
SAMPLING = SETTINGS["sampling"]
if (set(SAMPLING) != {"temperature", "top-k", "top-p", "seed"}
        or set(SETTINGS) != {"sampling", "search_limit", "max_iterations", "max_tool_calls",
                             "max_output_tokens", "timeout_seconds"}
        or any(type(v) is not int or v < 1 for k, v in SETTINGS.items() if k != "sampling")
        or SETTINGS["search_limit"] > 10):
    raise ValueError("Invalid local experiment configuration")


def metadata(size):
    revision, sha = SNAPSHOTS[size]
    return {"model_id": f"qwen2.5-{size}b", "snapshot": revision, "model_sha256": sha,
            "runtime_tag": "b8190", "runtime_sha256": RUNTIME_SHA256, **SAMPLING}


def _verify(file, expected):
    if hashlib.file_digest(file, "sha256").hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch for {Path(file.name).name}")


def _endpoint(proc, log):
    # Let the server reserve a port atomically. This banner follows model loading.
    deadline = time.monotonic() + 90
    with log.open(errors="replace") as stream:
        banner = ""
        while proc.poll() is None and time.monotonic() < deadline:
            banner += stream.read()
            match = re.search(r"server is listening on (http://127\.0\.0\.1:\d+)\s", banner)
            if match:
                return match[1] + "/v1/responses"
            time.sleep(0.1)
    raise RuntimeError(f"Local model startup failed or timed out (exit {proc.poll()})")


@contextmanager
def server(size):
    """Start one pinned model and clean up when the caller exits."""
    spec = metadata(size)
    cache = Path(os.environ.get("LOCAL_MODEL_DIR", "~/.cache/banking-harness")).expanduser().resolve()
    model = spec["model_id"]
    weights = cache / f"{model}-instruct-q4_k_m.gguf"
    with weights.open("rb") as f:
        _verify(f, spec["model_sha256"])

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        # Never execute a previously unpacked, potentially modified library.
        with (cache / "bin.tar.gz").open("rb") as f:
            _verify(f, RUNTIME_SHA256)
            f.seek(0)
            with tarfile.open(fileobj=f, mode="r:gz") as archive:
                selected = [m for m in archive if m.name.endswith("/llama-server") or ".so" in m.name]
                archive.extractall(root, members=selected, filter="data")
        cmd = [root / "llama-b8190/llama-server", "-m", weights, "--alias", model,
               "--host", "127.0.0.1", "--port", "0", "--offline", "--no-webui",
               "--threads", "4", "--parallel", "1", "--ctx-size", "4096", "--jinja",
               "--no-cache-prompt", "--cache-ram", "0"]
        for key, value in SAMPLING.items():
            cmd.extend(["--" + key, str(value)])
        log = root / "server.log"
        with log.open("wb") as output:
            proc = subprocess.Popen(cmd, cwd=root, env={"HOME": tmp},
                                    stdout=output, stderr=subprocess.STDOUT)
            try:
                yield _endpoint(proc, log), model
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
