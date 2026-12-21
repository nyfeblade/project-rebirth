from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from genesis2 import cli, stream, timeline, experiments
from genesis2.isolation import Refused
from test_stream import Client
from test_stream_core import PLAN, SETUP, raw
from test_broker import LOCK, MODEL


class StreamCli(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.lock = self.root / "client"
        self.lock.write_text(json.dumps(LOCK))
        self.plan = self.root / "plan"
        self.plan.write_text(json.dumps(PLAN))
        self.log = self.root / "stream"
        self.client = Client([raw(SETUP), raw("(out (get 0))")])
        self.make = self.enterContext(
            patch.object(stream, "Broker", return_value=self.client)
        )
        self.docker = self.enterContext(patch.object(cli, "Docker"))

    def command(self, *args, human=False):
        out = io.StringIO()
        with redirect_stdout(out):
            cli.main(([] if human else ["--json"]) + list(map(str, args)))
        return out.getvalue() if human else json.loads(out.getvalue())

    def launch(self, *args, human=False):
        return self.command(
            "stream",
            self.lock,
            self.plan,
            self.log,
            "--model",
            MODEL,
            *args,
            human=human,
        )

    def test_duplicate_options(self):
        for opts in [
            ("--repairs", "0", "--repairs=2"),
            ("--model=qwen3:8b",),
            ("--seed=10", "--seed", "10"),
        ]:
            with self.subTest(opts=opts), self.assertRaisesRegex(Refused, "duplicate"):
                self.launch("--dry-run", *opts)
        self.assertFalse(self.log.exists())
        self.docker.assert_not_called()

    def test_dry(self):
        plan = self.launch("--dry-run")
        self.assertFalse(plan["engine_checked"])
        self.assertFalse(plan["graded"])
        self.assertEqual(plan["max_calls"], 4)
        self.assertEqual(plan["max_generated_tokens"], 2048)
        self.assertEqual(plan["max_transactions"], 10)
        self.assertEqual(self.launch("--manual", "--dry-run")["max_transactions"], 4)
        self.assertIn("pending", self.launch("--dry-run", human=True))
        self.assertFalse(self.log.exists())
        self.docker.assert_not_called()
        self.make.assert_not_called()

    def test_preflight(self):
        for opts in [
            ("--seed", str(2**31 - 3)),
            ("--source", "trial"),
            ("--answers", "hidden"),
        ]:
            with self.assertRaises(Refused):
                self.launch(*opts)
        self.log.touch()
        with self.assertRaises(FileExistsError):
            self.launch()
        self.log.unlink()
        self.plan.write_text(json.dumps(PLAN | dict(outputs=[])))
        with self.assertRaises(Refused):
            self.launch()
        self.docker.assert_not_called()

    def test_totals(self):
        report = self.launch()
        self.assertEqual(self.command("verify", self.log), report)
        self.assertEqual(report["format"], stream.FORMAT)
        self.assertEqual(report["mission"], "ledger")
        self.assertEqual(report["dispatch"], "text")
        self.assertEqual(report["calls"], 2)
        self.assertAlmostEqual(report["elapsed"], 0.4)
        self.assertEqual(report["arms"]["open"]["tasks"], 4)
        self.assertEqual(report["arms"]["open"]["tokens"], 96)
        self.assertEqual(report["arms"]["open"]["prior_calls"], 2)
        self.assertIsNone(report["arms"]["open"]["passed"])
        self.assertEqual(report["stream"]["automatic"], 2)
        self.assertEqual(report["stream"]["install"], 1)
        self.assertEqual(report["stream"]["direct"], 1)
        self.assertEqual(report["stream"]["transactions"], 5)
        self.assertEqual(report["stream"]["requests"], 4)
        self.assertIn("without inference", self.command("verify", self.log, human=True))
        self.make.assert_called_once()

    def test_offline_paths(self):
        self.launch()
        view = self.command("inspect", self.log, "--at", 2)
        self.assertEqual(view["memory"]["values"][0], 2)
        action = view["details"][1]
        self.assertIsNone(action["raw"])
        self.assertEqual(action["program"], "(call 100)")
        self.assertEqual(action["route"], "automatic")
        self.assertEqual(action["tokens"], 0)
        self.assertEqual(action["handler"], 100)
        self.assertEqual(action["parts"][0]["kind"], "automatic")
        out = self.root / "snapshot"
        self.command("export", self.log, out, "--at", 3)
        self.assertEqual(json.loads(out.read_text())["snapshot"]["cells"][0], 10)
        r = self.command("call", self.log, "--entry", 100, "--requests", "[[12],[7]]")
        self.assertEqual([item["output"] for item in r["responses"]], [[22], [29]])
        self.assertEqual(
            experiments.checkpoint(self.log, 0, 2)["snapshot"]["cells"][0], 2
        )
        p = self.command(
            "tools",
            self.lock,
            self.root / "other",
            "--goal",
            "test",
            "--source",
            self.log,
            "--at",
            1,
            "--dry-run",
        )
        self.assertEqual(p["parent_digest"], view["digest"])
        with self.assertRaises(Refused):
            self.command("verify", self.log, "--parent", self.log)
        with self.assertRaises(Refused):
            self.command("compare", self.log)

    def test_timeline(self):
        self.launch()
        page = timeline.collect(self.log, start=2, limit=1)
        self.assertEqual(page["events"][0]["task"]["input"], [-3])
        self.assertEqual(page["events"][0]["input_tokens"], 0)
        self.assertEqual(page["events"][0]["program"], "(call 100)")
        self.assertNotIn("Return the previous balance.", json.dumps(page))
        self.assertNotIn("plan", page["summary"])
        target = self.root / "report.html"
        self.command("report", self.log, target)
        self.assertTrue(target.exists())

    def test_rollbacks_and_recovery_counts(self):
        self.make.return_value = Client(
            [
                raw("(store 100 (if (< (in 0) 0) (put 0 9) (out (in 0))))"),
                raw("(out (get 0))"),
                "{}",
                raw("(out 10)"),
            ]
        )
        report = self.launch()
        stats = report["stream"]
        self.assertEqual(stats["failed"], 1)
        self.assertEqual(stats["recoveries"], 1)
        self.assertEqual(stats["interruptions"], 1)
        self.assertEqual(stats["transactions"], 6)
        self.assertEqual(stats["automatic"], 0)
        self.assertEqual(report["calls"], 4)
        self.assertEqual(report["arms"]["open"]["commits"], 3)
        self.assertEqual(stats["discarded_transactions"], 2)

    def test_failed_and_successful_activations(self):
        self.make.return_value = Client(
            [
                raw("(store 100 (do (put 0 2) 0))"),
                raw("(store 100 (if (< (in 0) 0) (out 7) (/ 1 0)))"),
                raw("(put 101 777)"),
                raw("(out 3)"),
            ]
        )
        stats = self.launch()["stream"]
        self.assertEqual(stats["activations"], 3)
        self.assertEqual(stats["install"], 1)
        self.assertEqual(stats["component_errors"], 3)
        self.assertEqual(stats["interruptions"], 1)
        self.assertEqual(stats["failed"], 2)
        self.assertEqual(stats["discarded_transactions"], 5)
        self.assertIn("3 activations", self.command("verify", self.log, human=True))
        self.assertIn(
            "3 component errors", self.command("verify", self.log, human=True)
        )

    def test_viewer_payload_handler_address_zero_and_failed_attempt(self):
        import base64
        import re

        self.make.return_value = Client(
            [
                raw("(store 0 (if (< (in 0) 0) (do (put 3999 11) (/ 1 0)) (out 7)))"),
                raw("(store 40 (out 12))"),
                raw("(out 8)"),
            ]
        )
        self.launch()
        file = self.root / "trace.html"
        self.command("report", self.log, file)
        doc = file.read_text()
        blob = re.search('<template id="payload">([A-Za-z0-9+/=]+)</template>', doc)
        assert blob is not None
        payload = json.loads(base64.b64decode(blob[1], validate=True))
        setup, repair, auto, final = payload["events"]
        self.assertEqual(setup["handler"], 0)
        self.assertEqual(repair["prior"], 0)
        self.assertEqual(repair["handler"], 40)
        self.assertEqual([p["retained"] for p in repair["parts"]], [False, True, True])
        self.assertIn("zero", repair["parts"][0]["error"])
        self.assertEqual(repair["parts"][0]["writes"], 1)
        self.assertIsNone(auto["raw"])
        self.assertEqual(auto["program"], "(call 40)")
        self.assertEqual(auto["route"], "automatic")
        self.assertIsNone(final["prior"])
        self.assertEqual(payload["summary"]["stream"]["recoveries"], 1)

    def test_planned_dry_run(self):
        plan = self.launch("--dry-run", "--plan-first", "batch-first")
        self.assertEqual(plan["order"], "batch-first")
        self.assertEqual(plan["max_calls"], 6)
        self.assertEqual(plan["max_planning_calls"], 2)
        self.assertEqual(plan["max_generated_tokens"], 3072)
        self.assertEqual(plan["max_transactions"], 10)
        self.assertEqual(plan["prompt_version"], 2)
        text = self.launch("--dry-run", "--plan-first", "once-first", human=True)
        self.assertIn("once-first", text)
        self.assertIn("2 planning", text)
        self.assertIn("6 model", text)
        manual = self.launch("--dry-run", "--plan-first", "once-first", "--manual")
        self.assertEqual(manual["max_calls"], 4)
        self.assertEqual(manual["max_planning_calls"], 0)
        self.assertEqual(manual["order"], "once-first")
        self.assertEqual(manual["max_generated_tokens"], 2048)
        self.assertFalse(self.log.exists())
        with self.assertRaises(Refused):
            self.launch("--plan-first", "once-first", "--seed", str(2**31 - 5))
        with self.assertRaises(Refused):
            self.launch("--plan-first", "unsupported")
        self.docker.assert_not_called()
        self.make.assert_not_called()

    def test_planned_launch(self):
        from test_planned_stream import Planner, BATCH

        planner = Planner([BATCH, '{"strategy":"secret"}'])
        self.make.side_effect = lambda *args, **kw: (
            planner if kw.get("mode") == "strategy" else self.client
        )
        out = self.launch("--plan-first", "once-first", human=True)
        self.assertIn("Strategy order once-first", out)
        self.assertIn("2 planning decisions", out)
        self.assertIn("2 code decisions", out)
        self.assertIn("strategy batch", out)
        self.assertIn("strategy invalid", out)
        self.assertNotIn("secret", out)
        result = self.command("verify", self.log)
        self.assertEqual(result["stream"]["plans_invalid"], 1)
        self.assertEqual(result["calls"], 4)
        self.assertEqual(result["stream"]["planning_tokens"], 96)

    def test_repair_reservation(self):
        variants = [
            ([], (12, 26)),
            (["--manual"], (12, 12)),
            (["--plan-first", "once-first"], (14, 26)),
            (["--manual", "--plan-first", "batch-first"], (12, 12)),
        ]
        for flags, (calls, transactions) in variants:
            data = self.launch("--repairs", "2", "--dry-run", *flags)
            self.assertEqual(data["max_calls"], calls)
            self.assertEqual(data["max_generated_tokens"], 512 * calls)
            self.assertEqual(data["max_transactions"], transactions)
            self.assertEqual(data["repairs"], 2)
            self.assertEqual(data["prompt_version"], 3)
        self.assertIn("2 extra", self.launch("--repairs", "2", "--dry-run", human=True))
        for bad in ["-1", "3", "a"]:
            with self.assertRaises(Refused):
                self.launch("--repairs", bad)
        with self.assertRaises(Refused):
            self.launch("--repairs", "2", "--seed", str(2**31 - 11))
        self.docker.assert_not_called()
        self.make.assert_not_called()

    def test_repair_live_like_progress(self):
        self.client.programs = iter(["not a program", raw(SETUP), raw("(out (get 0))")])
        text = self.launch("--repairs", "1", human=True)
        self.assertIn("1 extra", text)
        self.assertIn("1 repair", text)
        self.assertNotIn("not a program", text)
        verified = self.command("verify", self.log)
        self.assertEqual(verified["stream"]["repair_calls"], 1)
        self.assertEqual(verified["calls"], 3)
