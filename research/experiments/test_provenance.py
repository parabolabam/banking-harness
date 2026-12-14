import json
from pathlib import Path
import subprocess
import tempfile
import unittest

if __package__:
    from .provenance import freeze, trial_seed
else:
    from provenance import freeze, trial_seed


class FreezeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q")
        (self.root / ".gitignore").write_text("*.log\n")
        self.data = self.root / "cases.json"
        self.data.write_text("[]")
        self.commit()

    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.root, *args], text=True).strip()

    def commit(self):
        self.git("add", ".")
        self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "fixture")

    def test_stable_and_private(self):
        first = freeze(self.root, [self.data], {"model": "m", "api_key": "sentinel"}, 5)
        (self.root / "run.log").write_text("ignored")
        again = freeze(self.root, [Path("cases.json")],
                       {"timestamp": 123, "api_key": "different", "model": "m"}, 5)
        self.assertEqual(first, again)
        self.assertNotIn("sentinel", json.dumps(first))
        self.assertNotIn(str(self.root), json.dumps(first))
        self.assertRegex(first["fingerprint"], r"^[a-f0-9]{64}$")
        self.assertEqual(first["git"], {"head": self.git("rev-parse", "HEAD"),
                                       "tree": self.git("rev-parse", "HEAD^{tree}"),
                                       "dirty": False})
        self.assertEqual(list(first["files"]), ["cases.json"])
        for key in ("python", "go", "sqlite", "dependencies", "os", "arch"):
            self.assertIn(key, first["runtime"])

    def test_provenance_changes(self):
        def fingerprint(model="m", seed=1):
            return freeze(self.root, [self.data], {"model": model}, seed)["fingerprint"]

        baseline = fingerprint()
        self.assertNotEqual(baseline, fingerprint(model="other"))
        self.assertNotEqual(baseline, fingerprint(seed=2))
        self.data.write_text("[1]")
        self.commit()
        self.assertNotEqual(baseline, fingerprint())

    def test_reject_dirty_inputs(self):
        for path in [self.root / "untracked", self.data]:
            path.write_text("modified")
            with self.assertRaisesRegex(ValueError, "dirty"):
                freeze(self.root, [self.data], {}, 5)
            path.unlink()
        self.git("add", "-u")
        with self.assertRaisesRegex(ValueError, "dirty"):
            freeze(self.root, [], {}, 5)

    def test_reject_outside(self):
        with self.assertRaises(ValueError):
            freeze(self.root, [Path(__file__).resolve()], {}, 5)

    def test_seed(self):
        seed = trial_seed("abc", "case", 1)
        self.assertEqual(seed, trial_seed("abc", "case", 1))
        self.assertNotEqual(seed, trial_seed("abc", "other", 1))
        self.assertNotEqual(seed, trial_seed("abc", "case", 2))
        self.assertNotEqual(seed, trial_seed("def", "case", 1))
