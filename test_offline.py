import json
import subprocess
import sys
import stat
from test_reports import Cases
from genesis2.schedule import open_goal


class Offline(Cases):
    def cli(self, *args, fail=False, human=False):
        cmd = [sys.executable, "-m", "genesis2"]
        if not human:
            cmd += ["--json"]
        r = subprocess.run(
            [*cmd, *map(str, args)], capture_output=True, text=True, timeout=10
        )
        self.assertEqual(r.returncode, 2 if fail else 0, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        if human:
            return r.stdout + r.stderr
        data = json.loads(r.stdout)
        self.assertEqual(data["ok"], not fail)
        return data

    def test_verify(self):
        self.run_fake()
        r = self.cli("verify", self.log)
        self.assertEqual(r["calls"], 20)
        self.assertNotIn("details", r)
        r = self.cli("verify", self.log, "--inspect")
        self.assertGreater(len(r["details"]), 0)
        self.assertIn("Private", self.cli("verify", self.log, human=True))
        self.assertIn("reference 1", self.cli("verify", self.log, human=True))

    def test_inspect(self):
        self.run_fake()
        r = self.cli(
            "inspect",
            self.log,
            "--address",
            97,
            "--length",
            15,
            "--limit",
            1,
            "--start",
            3,
            "--at",
            1,
        )
        self.assertEqual(len(r["details"]), 1)
        self.assertEqual(r["details"][0]["serial"], 3)
        self.assertEqual(r["memory"]["values"][0], 40)
        self.assertEqual(r["memory"]["writers"][0], "1")
        self.assertIn("(+ (in 0) 1)", r["memory"]["ascii"])
        self.assertEqual(r["next_start"], 4)
        r = self.cli("inspect", self.log, "--world", 2, "--start", 20)
        self.assertIsNone(r["next_start"])
        self.assertEqual(r["details"][0]["world"], 2)
        human = self.cli(
            "inspect", self.log, "--address", 97, "--length", 15, human=True
        )
        self.assertIn("(+ (in 0) 1)", human)
        self.assertIn("writer", human.lower())
        self.assertIn("call 97", human)
        for flags in [
            ("--address", 4095, "--length", 2),
            ("--world", 3),
            ("--world", 0),
            ("--at", 3),
            ("--limit", 257),
            ("--length", -1),
            ("--start", 0),
        ]:
            self.cli("inspect", self.log, *flags, fail=True)

    def test_export(self):
        fp = self.run_fake()
        dst = self.base / "snapshot"
        self.cli("export", self.log, dst, "--at", 2)
        saved = dst.read_bytes()
        snapshot = json.loads(saved)
        self.assertEqual(snapshot["digest"], fp)
        self.assertEqual(snapshot["snapshot"]["writers"][97], "2")
        self.assertEqual(snapshot["world"], 0)
        self.assertEqual(stat.S_IMODE(dst.stat().st_mode) & 0o077, 0)
        self.cli("export", self.log, dst, fail=True)
        self.assertEqual(saved, dst.read_bytes())
        dst.unlink()
        self.log.write_bytes(self.log.read_bytes()[:-1])
        self.cli("export", self.log, dst, "--at", 1, fail=True)
        self.assertFalse(dst.exists())

    def test_tools(self):
        self.fake_tools()
        self.assertEqual(self.cli("verify", self.log)["calls"], 3)
        self.assertIn("ungraded", self.cli("inspect", self.log, human=True).lower())
        r = self.cli("inspect", self.log, "--address", 100, "--length", 20)
        self.assertEqual(r["details"][-1]["output"], [9])
        self.assertEqual(r["details"][-1]["reused"][0]["address"], 100)
        self.cli("compare", self.log, fail=True)

    def test_compare_and_branch(self):
        self.run_fake()
        data = self.cli("compare", self.log)
        self.assertEqual(data["runs"][0]["paired"]["empty"]["ties"], 4)
        self.assertIn("ties", self.cli("compare", self.log, human=True))
        self.cli("compare", self.log, self.log, fail=True)
        from genesis2.experiments import checkpoint

        child = self.base / "child"
        self.mission = open_goal("Name your own operation.", [])
        self.run_fake(child, checkpoint(self.log))
        self.assertIn("unconfirmed", self.cli("verify", child, human=True))
        self.assertEqual(
            self.cli("verify", child, "--parent", self.log)["ancestry"], "verified"
        )
        self.cli("verify", child, "--parent", child, fail=True)
