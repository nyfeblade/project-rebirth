"""Caller-owned dictionaries and progress callbacks cannot revise a reservation."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from genesis2 import benchmark, experiments, interactive, reports, schedule
from genesis2.broker import Broker
from test_broker import LOCK, MODEL
from test_experiments import Policy
from test_evidence import CONFIG as OLD, FakeClient
from test_schedule import MISSION, CONFIG, ask
import test_interactive as native

ONE = CONFIG | dict(generations=1, worlds=1, workers=1, tries=1)


class Observers(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "trial"

    def study(self, mission, observer):
        with patch.object(experiments, "Broker", Policy):
            return experiments.run(
                self.path, None, deepcopy(LOCK), MODEL, ONE, mission, observer
            )

    def test_caller_cannot_extend_job(self):
        mission = deepcopy(MISSION)
        events = []

        def observe(row):
            if not events:
                mission["steps"].append(deepcopy(mission["steps"][-1]))
            events.append(row)

        sig = self.study(mission, observe)
        self.assertEqual(len(events), 4)
        self.assertEqual(experiments.replay(self.path).digest, sig)

    def test_progress_cannot_change_retention(self):
        def alter(row):
            row["receipt"]["committed"] = False

        sig = self.study(MISSION, alter)
        r = experiments.replay(self.path)
        self.assertEqual(r.digest, sig)
        self.assertTrue(r.worlds[0].cells[97])

    def test_trace_and_replay_callbacks(self):
        sig = self.study(MISSION, None)

        def mutate(event, *worlds):
            event["receipt"]["committed"] = False
            event["answer"]["raw"] = "unused"

        self.assertEqual(
            experiments.replay(self.path, mutate, on_trace=mutate).digest, sig
        )
        self.assertEqual(experiments.replay(self.path, on_trace=mutate).digest, sig)

    def test_finish_does_not_relabel_report(self):
        self.study(MISSION, None)

        def alter(result):
            result.header["config"]["worlds"] = 17
            result.header["identity"]["profile"]["name"] = "other"

        original = reports.summarize(self.path)
        self.assertEqual(reports.summarize(self.path, finish=alter), original)

    def test_schedule_does_not_share_reservation(self):
        plan = deepcopy(ONE)
        requests = []

        def record(event):
            plan.update(tries=3, workers=3, seed=333)
            event["receipt"]["committed"] = False

        def respond(task, seed):
            requests.append(seed)
            return ask(task, seed)

        worlds = schedule.play(plan, MISSION, respond, record)
        self.assertEqual(requests, [43, 59, 59, 59])
        self.assertTrue(worlds[0].cells[97])

    def test_native_replay(self):
        study = native.Interactive("test_replay")
        study.setUp()
        self.addCleanup(study.doCleanups)
        sig = study.run_case()

        def alter(event, *worlds):
            event["program"] = "bogus"
            event["receipt"]["output"].append(101)

        self.assertEqual(interactive.replay(study.log, alter).digest, sig)
        self.assertEqual(interactive.replay(study.log, on_trace=alter).digest, sig)

    def test_native_progress_and_input(self):
        study = native.Interactive("test_replay")
        study.setUp()
        self.addCleanup(study.doCleanups)
        config: dict = deepcopy(native.CONF)

        def alter(row):
            config["inputs"][0] = 42
            row["program"] = "edited"

        sig = interactive.run(study.log, None, LOCK, MODEL, **config, observe=alter)
        rows = []
        self.assertEqual(interactive.replay(study.log, rows.append).digest, sig)
        self.assertEqual(rows[-1]["receipt"]["output"], [9])

    def test_benchmark_rotation(self):
        config = deepcopy(OLD)

        def alter(row):
            if row["arm"] == "selection":
                row["parents"].clear()
            config["seed"] = 57

        with patch.object(benchmark, "Broker", FakeClient):
            sig = benchmark.run(self.path, None, LOCK, MODEL, config, alter)
        replayed = []
        self.assertEqual(benchmark.verify(self.path, replayed.append)[1], sig)
        self.assertEqual(len([r for r in replayed if r["arm"] == "selection"]), 2)
        self.assertEqual(benchmark.verify(self.path, alter)[1], sig)

    def test_locked_image(self):
        identity: dict = deepcopy(LOCK)
        with patch("genesis2.broker.Provider"):
            client = Broker(None, identity, MODEL, budget=2)
        identity["image"] = "sha256:" + "e" * 64
        identity["profile"]["name"] = "codex"
        self.assertEqual(client.identity, LOCK)
