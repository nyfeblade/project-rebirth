import io
import json
from contextlib import redirect_stdout
from unittest.mock import patch

from genesis2 import cli, experiments, offline
from genesis2.isolation import Refused
from test_reports import Cases
from test_broker import LOCK
from test_delivery import Builder, mission


class Projects(Cases):
    def setUp(self):
        super().setUp()
        self.lock = self.base / "lock"
        self.lock.write_text(json.dumps(LOCK))
        self.docker = self.enterContext(patch.object(cli, "Docker"))
        self.enterContext(patch.object(experiments, "Broker", Builder))

    def invoke(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            cli.main(["--json", *map(str, args)])
        return json.loads(out.getvalue())

    def create(self):
        path = self.base / "custom"
        path.write_text(json.dumps(mission()))
        return self.invoke("run", self.lock, self.log, "--custom", path)

    def test_plan(self):
        self.assertEqual(
            set(self.invoke("catalog")["projects"]),
            {"counter", "invoice", "edits", "quotes", "archive"},
        )
        plan = self.invoke(
            "run", self.lock, self.log, "--project", "edits", "--dry-run", "--tries", 3
        )
        self.assertEqual(plan["max_calls"], 24)
        self.assertEqual(plan["format"], experiments.DELIVERY)
        for project, ceiling in [("quotes", 18), ("archive", 24)]:
            plan = self.invoke(
                "run", self.lock, self.log, "--project", project, "--dry-run"
            )
            self.assertEqual(plan["max_calls"], ceiling)
            self.assertEqual(plan["format"], experiments.DELIVERY)
        self.assertFalse(self.log.exists())
        self.docker.assert_not_called()

    def test_details(self):
        result = self.create()
        self.assertEqual(result, self.invoke("verify", self.log))
        self.assertEqual(result["token_cost_with_training"], 242)
        inherit = result["arms"]["inherit"]
        self.assertEqual(inherit["retained"], 1)
        self.assertEqual(result["arms"]["empty"]["retained"], 0)
        self.assertEqual(inherit["private_entry_calls"], 4)
        self.assertEqual(inherit["private_prior_calls"], 0)
        self.assertEqual(inherit["private_requests"], 4)
        details = self.invoke("inspect", self.log)["details"]
        self.assertFalse(details[1]["retained"])
        self.assertTrue(details[-1]["retained"])
        self.assertEqual(details[-1]["entry"], 0)
        self.assertEqual(details[-1]["entry_reused"][0]["authors"], ["1"])
        out = io.StringIO()
        with redirect_stdout(out):
            offline.display(result)
        self.assertIn("entry", out.getvalue().lower())
        child = self.base / "branch"
        fork = self.invoke(
            "resume", self.lock, self.log, child, "--project", "counter", "--at", 4
        )
        self.assertEqual(fork["ancestry"], "verified")

    def test_call(self):
        before = self.create()
        self.docker.reset_mock()
        result = self.invoke(
            "call", self.log, "--at", 1, "--entry", 0, "--requests", "[[4],[-7],[11]]"
        )
        self.assertEqual(result["digest"], before["digest"])
        self.assertEqual([r["output"] for r in result["responses"]], [[4], [-3], [8]])
        self.assertEqual(result["responses"][0]["calls"][0]["address"], 0)
        self.assertEqual(result["responses"][0]["changed"], {"500": 4})
        self.assertEqual(self.invoke("verify", self.log), before)
        self.assertEqual(
            self.invoke("inspect", self.log, "--address", 500, "--length", 1)["memory"][
                "values"
            ],
            [0],
        )
        self.docker.assert_not_called()

    def test_fault_stops_requests(self):
        self.create()
        r = self.invoke("call", self.log, "--entry", 0, "--requests", "[[4],[],[11]]")
        self.assertFalse(r["completed"])
        self.assertEqual(len(r["responses"]), 2)
        self.assertIn("input", r["responses"][1]["error"])
        for extra in [("--at", 2), ("--world", 2)]:
            with self.assertRaises(Refused):
                self.invoke(
                    "call", self.log, "--entry", 0, "--requests", "[[4]]", *extra
                )
        for entry, case in [
            (4096, "[[]]"),
            (-1, "[[]]"),
            (0, "[]"),
            (0, "[[true]]"),
            (0, "[[2147483648]]"),
            (0, "[0]"),
            (0, json.dumps([[]] * 17)),
        ]:
            with self.assertRaises(Refused):
                self.invoke("call", self.log, "--entry", entry, "--requests", case)
