from contextlib import redirect_stdout
import io
import json
from unittest.mock import patch

from genesis2 import cli, experiments, interactive
from genesis2.isolation import Refused
from test_experiments import Policy
from test_reports import Cases
from test_broker import LOCK
from test_schedule import MISSION
import test_interactive


class Operator(Cases):
    def setUp(self):
        super().setUp()
        self.lock = self.base / "lock"
        self.lock.write_text(json.dumps(LOCK))
        self.docker = self.enterContext(patch.object(cli, "Docker"))
        self.enterContext(patch.object(experiments, "Broker", Policy))

    def invoke(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            cli.main(["--json", *map(str, args)])
        return json.loads(out.getvalue())

    def test_catalog_and_offline_budget(self):
        self.assertIn("workshop", self.invoke("catalog")["missions"])
        a = self.invoke(
            "run",
            self.lock,
            self.log,
            "--mission",
            "workshop",
            "--dry-run",
            "--tries",
            2,
        )
        self.assertEqual(a["max_calls"], 10)
        self.assertEqual(a["max_generated_tokens"], 5120)
        self.assertEqual(a["client"], "claude")
        self.assertFalse(self.log.exists())
        self.docker.assert_not_called()

    def test_open_then_branch(self):
        r = self.invoke(
            "run",
            self.lock,
            self.log,
            "--goal",
            "Build your own counter.",
            "--input",
            "[1,2]",
            "--workers",
            "2",
        )
        self.assertEqual(r["calls"], 2)
        self.assertEqual(r["arms"]["open"]["commits"], 2)
        child = self.base / "child"
        r2 = self.invoke(
            "resume", self.lock, self.log, child, "--goal", "Continue.", "--at", 1
        )
        self.assertEqual(r2["ancestry"], "verified")
        self.assertEqual(r2["parent"]["digest"], r["digest"])
        self.assertEqual(r2["parent"]["world"], 1)
        self.assertEqual(experiments.checkpoint(child)["snapshot"]["cells"][0], 2)
        with self.assertRaises(FileExistsError):
            self.invoke("run", self.lock, self.log, "--goal", "Refuse.")

    def test_custom(self):
        path = self.base / "custom"
        path.write_text(json.dumps(MISSION))
        r = self.invoke("run", self.lock, self.log, "--custom", path, "--workers", 2)
        self.assertEqual(r["mission"], "lab")
        self.assertEqual(r["arms"]["train"]["tasks"], 2)
        self.assertEqual(r["arms"]["inherit"]["prior_calls"], 1)

    def test_invalid(self):
        for extra in [
            ("--goal", "Hi", "--input", "[true]"),
            ("--workers", 0, "--goal", "Ok"),
            ("--mission", "workshop", "--input", "[5]"),
            ("--goal", "Ok", "--budget", 1),
        ]:
            with self.assertRaises(Refused):
                self.invoke("run", self.lock, self.log, *extra)
        self.docker.assert_not_called()
        self.assertFalse(self.log.exists())

    def test_tool_budget(self):
        a = self.invoke(
            "tools",
            self.lock,
            self.log,
            "--goal",
            "Experiment",
            "--steps",
            5,
            "--dry-run",
        )
        self.assertEqual(a["max_calls"], 5)
        self.assertEqual(a["max_generated_tokens"], 2560)
        self.docker.assert_not_called()
        self.assertFalse(self.log.exists())

    def test_tool_cli(self):
        script = test_interactive.Interactive()
        script.setUp()
        self.addCleanup(script.doCleanups)
        r = self.invoke(
            "tools",
            self.lock,
            self.log,
            "--goal",
            "Experiment",
            "--steps",
            3,
            "--input",
            "[6]",
        )
        self.assertEqual(r["format"], interactive.FORMAT)
        self.assertEqual(r["arms"]["open"]["prior_calls"], 1)
        self.assertEqual(r["calls"], 3)

    def test_dry_run_missing_directory(self):
        with self.assertRaises(Refused):
            self.invoke(
                "run",
                self.lock,
                self.base / "absent" / "log",
                "--dry-run",
                "--goal",
                "Hello",
            )
        self.docker.assert_not_called()

    def test_world_two(self):
        self.invoke("run", self.lock, self.log, "--worlds", 2, "--goal", "Build")
        result = self.invoke(
            "resume",
            self.lock,
            self.log,
            self.base / "sub",
            "--world",
            2,
            "--goal",
            "Continue",
        )
        self.assertEqual(result["parent"]["world"], 2)
        self.assertEqual(result["policy"], "local-container-1")
        self.assertEqual(result["runtime"]["interfaces"], ["lo"])
        self.assertEqual(result["runtime"]["capabilities"], 0)
