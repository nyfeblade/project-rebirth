from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from genesis2 import reports, experiments, interactive
from genesis2.isolation import Refused
from genesis2.schedule import open_goal
from test_experiments import Policy
from test_broker import LOCK, MODEL
from test_schedule import CONFIG, MISSION
import test_interactive


class Cases(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.log = self.base / "study"
        self.cfg = CONFIG.copy()
        self.mission = MISSION

    def run_fake(self, path=None, parent=None):
        with patch.object(experiments, "Broker", Policy):
            return experiments.run(
                path or self.log,
                None,
                LOCK,
                MODEL,
                self.cfg,
                self.mission,
                parent=parent,
            )

    def fake_tools(self):
        script = test_interactive.Interactive()
        script.setUp()
        self.addCleanup(script.doCleanups)
        script.log = self.log
        return script.run_case()


class Reports(Cases):
    def test_stats(self):
        fp = self.run_fake()
        summary = reports.summarize(self.log)
        self.assertEqual(summary["digest"], fp)
        self.assertEqual(summary["config"], CONFIG)
        self.assertEqual(summary["driver"], experiments.driver_id())
        self.assertEqual(summary["client"], "claude")
        self.assertEqual(summary["mission"], "lab")
        self.assertEqual(summary["ancestry"], "root")
        self.assertEqual(summary["calls"], 20)
        self.assertEqual(summary["elapsed"], 5.0)
        self.assertEqual(summary["token_cost_with_training"], 121 * 12)
        self.assertEqual(summary["paired"]["empty"], dict(wins=0, ties=4, losses=0))
        inherit = summary["arms"]["inherit"]
        self.assertEqual(inherit["tasks"], 4)
        self.assertEqual(inherit["passed"], 4)
        self.assertEqual(inherit["attempts"], 4)
        self.assertEqual(inherit["commits"], 0)
        self.assertEqual(inherit["prior_calls"], 4)
        self.assertEqual(inherit["private_prior_calls"], 8)
        self.assertEqual(inherit["probes"], 8)
        self.assertEqual(inherit["tokens"], 484)
        self.assertGreater(inherit["fuel"], 0)
        self.assertEqual(summary["arms"]["empty"]["prior_calls"], 0)
        self.assertEqual(summary["arms"]["equipped"]["prior_calls"], 4)
        self.assertEqual(summary["arms"]["train"]["commits"], 8)

    def test_no_score_for_open(self):
        self.mission = open_goal("No score.", [])
        self.run_fake()
        summary = reports.summarize(self.log)
        self.assertIsNone(summary["arms"]["open"]["passed"])
        self.assertEqual(summary["arms"]["open"]["commits"], 8)
        self.assertIsNone(summary["token_cost_with_training"])
        self.assertEqual(summary["paired"], {})
        self.assertEqual(summary["worlds"][0]["occupied"], 1)
        with self.assertRaises(Refused):
            reports.compare([self.log])

    def test_failed_retries(self):
        import copy

        self.mission = copy.deepcopy(MISSION)
        self.mission["steps"][0]["expected"] = [10]
        self.run_fake()
        arm = reports.summarize(self.log)["arms"]["train"]
        self.assertEqual(arm["tasks"], 8)
        self.assertEqual(arm["attempts"], 16)
        self.assertEqual(arm["passed"], 0)
        self.assertEqual(arm["tokens"], 16 * 121)
        self.assertEqual(arm["commits"], 0)

    def test_comparability(self):
        self.run_fake()
        second = self.base / "other"
        self.assertEqual(len(reports.compare([self.log])["runs"]), 1)
        with self.assertRaises(Refused):
            reports.compare([self.log, self.log])
        self.cfg.update(seed=99)
        self.run_fake(second)
        with self.assertRaises(Refused):
            reports.compare([self.log, second])
        second.unlink()
        self.cfg = CONFIG.copy()
        from test_experiments import IMAGE
        from genesis2.broker import lock

        def variant(self, task, seed):
            row = former(self, task, seed)
            row["elapsed"] = 0.5
            return row

        former = Policy.ask
        with (
            patch.object(experiments, "Broker", Policy),
            patch.object(Policy, "ask", variant),
        ):
            experiments.run(
                second, None, lock("codex", IMAGE), MODEL, self.cfg, MISSION
            )
        runs = reports.compare([self.log, second])["runs"]
        self.assertEqual([r["client"] for r in runs], ["claude", "codex"])
        self.assertEqual(runs[1]["elapsed"], 10.0)

    def test_tool_summary_and_verified_branch(self):
        fp = self.fake_tools()
        got = reports.summarize(self.log)
        self.assertEqual(got["mission"], "tools")
        self.assertEqual(got["format"], interactive.FORMAT)
        self.assertEqual(got["calls"], 3)
        self.assertIsNone(got["arms"]["open"]["passed"])
        self.assertEqual(got["arms"]["open"]["prior_calls"], 1)
        self.assertEqual(got["arms"]["open"]["commits"], 2)
        self.assertGreater(got["elapsed"], 0)
        with self.assertRaises(Refused):
            experiments.checkpoint(self.log, 0, 2)
        cp = experiments.checkpoint(self.log, 0, 1)
        self.assertEqual(cp["digest"], fp)
        self.assertEqual(cp["snapshot"]["writers"][100], "1")
        child = self.base / "child"
        self.run_fake(child, parent=cp)
        self.assertEqual(reports.summarize(child)["ancestry"], "unconfirmed")
        self.assertEqual(
            reports.summarize(child, parent=self.log)["ancestry"], "verified"
        )
        with self.assertRaises(Refused):
            reports.summarize(self.log, parent=child)

    def test_truncated(self):
        self.run_fake()
        self.log.write_bytes(self.log.read_bytes()[:-2])
        with self.assertRaises(Refused):
            reports.summarize(self.log)
