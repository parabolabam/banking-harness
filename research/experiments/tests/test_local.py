"""Offline checks for the opt-in local inference bridge."""

import json
import os
import threading
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

import bridge
import local


@contextmanager
def fixture(status=200, search=False):
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            seen.append((self.path, self.headers, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            payload = {"output": [{"type": "message", "role": "assistant",
                                   "content": [{"type": "output_text", "text": json.dumps(dict(message="hello")) if "text" in seen[-1][2] else "hello"}]}],
                       "usage": {"input_tokens": 23, "output_tokens": 4}, "status": "completed"}
            if search and len(seen[-1][2]["input"]) == 1:
                payload["output"] = [dict(type="function_call", name="search_knowledge",
                                          call_id="a", arguments='{"query":"CLABE","limit":1}')]
            self.send_response(status)
            self.send_header("Location", "/other")
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode())

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1/responses", seen
        finally:
            server.shutdown()
            thread.join()


class LocalTests(unittest.TestCase):
    def test_reject_nonlocal_or_ambiguous_url(self):
        for host in ["localhost", "example.org", "192.0.2.1", "key@127.0.0.1",
                     "127.0.0.1:10/path", "127.0.0.1?evil", "127.0.0.1#evil", "127.0.0.1\n"]:
            with self.subTest(host=host), self.assertRaises(ValueError):
                local.reflect(f"http://{host}:1010/v1/responses", "test", "example")

    def test_reflection(self):
        with fixture() as (url, seen):
            self.assertEqual(local.reflect(url, "model", "rewrite"), "hello")
            self.assertFalse(seen[0][2]["store"])
            self.assertNotIn("Authorization", seen[0][1])
        with fixture(307) as (url, seen):
            with self.assertRaises(RuntimeError):
                local.reflect(url, "model", "rewrite")
            self.assertEqual(len(seen), 1)

    def test_real_harness(self):
        root = Path(bridge.__file__).resolve().parents[2]
        corpus = root / "research/retrieval/plata.json"
        with fixture() as (url, seen), patch.dict(os.environ, {"HARNESS_API_KEY": "sensitive",
                                                               "LANGFUSE_PUBLIC_KEY": "sensitive"}):
            with local.agent(root, url, "local", corpus, "test prompt") as ask:
                for query in ("first", "second"):
                    row = ask(query)
                    self.assertEqual(row["answer"], "hello")
                    self.assertEqual(row["stop"], "")
                    self.assertEqual((row["input_tokens"], row["output_tokens"]), (23, 4))
                    self.assertGreater(row["latency_ms"], 0)
                    path, headers, body = seen[-1]
                    self.assertNotIn("Authorization", headers)
                    self.assertEqual(path, "/v1/responses")
                    self.assertEqual(body["instructions"], "test prompt")
                    self.assertEqual(body["input"], [{"role": "user", "content": query}])
                    self.assertEqual(body["tools"][0]["name"], "search_knowledge")
                    self.assertEqual(body["max_output_tokens"], 128)

    def test_search_evidence(self):
        root = Path(bridge.__file__).resolve().parents[2]
        corpus = root / "research/retrieval/plata.json"
        with fixture(search=True) as (url, seen):
            with local.agent(root, url, "local", corpus, "test") as ask:
                result = ask("private")
                self.assertEqual(result["searches"], [["clabe-destino"]])
                self.assertEqual(len(seen), 2)
                self.assertEqual(result["answer"], "hello")

    def test_track_requested_search_limit(self):
        root = Path(bridge.__file__).resolve().parents[2]
        corpus = root / "research/retrieval/plata.json"
        with fixture(search=True) as (url, _):
            with local.agent(root, url, "local", corpus, "test") as ask:
                result = ask("private")
        self.assertEqual(result["search_limits"], [1])
        self.assertEqual(result["stop"], "invalid_tool")
