from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from genesis2 import experiments as lab
from genesis2.broker import driver_id, text_id
from genesis2.evidence import Writer
from genesis2.isolation import Refused
from genesis2.supervisor import expected
from genesis2.schedule import open_goal
from provider import DIGESTS
from test_broker import LOCK, IMAGE, MODEL
from test_schedule import MISSION, CONFIG


class Policy:
    def __init__(self, *a, **kw):
        self.requests = 0
        self.last_usage = None
        self.driver = driver_id()
        self.model = a[2]

    def ask(self, task, seed):
        if "Remember" in task:
            program = "(do (store 97 (+ (in 0) 1)) (out (call 97)))"
        elif "Increment any" in task:
            program = "(out (call 97))" if "97.." in task else "(out (+ (in 0) 1))"
        else:
            program = "(put 0 (+ 1 (get 0)))"
        self.requests += 1
        self.last_usage = dict(input=101, output=20, seconds=0.2)
        return dict(
            raw=json.dumps({"program": program}),
            **self.last_usage,
            task_sha256=text_id(task),
            proof=dict(
                policy="local-container-1",
                image=IMAGE,
                driver_sha256=self.driver,
                runtime=expected()["kernel"],
                removed=True,
            ),
            mode="machine",
            model=self.model,
            digest=DIGESTS[self.model],
            client_tools=0,
            model_tools=0,
            seed=seed,
            elapsed=0.25,
        )


class Experiments(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.log = self.base / "study"
        self.open = open_goal("Keep your own counter.", [])

    def run_fake(self, path, mission=MISSION, config=CONFIG, parent=None):
        with patch.object(lab, "Broker", Policy):
            return lab.run(path, None, LOCK, MODEL, config, mission, parent=parent)

    def test_lifecycle(self):
        fingerprint = self.run_fake(self.log)
        rows = []
        with patch.object(lab, "Broker", side_effect=AssertionError):
            result = lab.replay(self.log, rows.append)
        self.assertEqual(result.digest, fingerprint)
        self.assertEqual(len(result.worlds), 2)
        self.assertEqual(len(rows), 20)
        self.assertEqual(result.worlds[0].cells[97], 40)
        self.assertEqual(result.header["mission"], MISSION)
        self.assertEqual(sum(t["receipt"]["probes"] for t in rows), 24)

    def test_parent_and_fork(self):
        self.run_fake(self.log, self.open)
        result = lab.replay(self.log)
        self.assertEqual(result.worlds[0].cells[0], 4)
        early = lab.checkpoint(self.log, world=0, at=1)
        self.assertEqual(early["snapshot"]["cells"][0], 1)
        for world, at in [(1, 1), (0, 999), (7, None), (-1, None)]:
            with self.assertRaises(Refused):
                lab.checkpoint(self.log, world=world, at=at)
        child = self.base / "child"
        cfg = CONFIG | dict(worlds=1, workers=1, generations=1)
        self.run_fake(child, self.open, cfg, early)
        trial = lab.replay(child, parent_path=self.log)
        self.assertEqual(trial.worlds[0].cells[0], 2)
        self.assertEqual(trial.header["parent"]["digest"], result.digest)
        self.assertEqual(lab.replay(self.log).worlds[0].cells[0], 4)
        with self.assertRaises(Refused):
            lab.replay(child, parent_path=child)
        self.assertEqual(lab.replay(child).digest, trial.digest)

    def test_restore_provenance(self):
        self.run_fake(self.log)
        parent = lab.checkpoint(self.log, 0, None)
        child = self.base / "child"
        self.run_fake(child, self.open, CONFIG, parent)
        trial = lab.replay(child)
        self.assertTrue(trial.worlds[0].writers[97].startswith(parent["digest"] + ":"))

    def test_budget(self):
        with self.assertRaises(Refused):
            self.run_fake(self.log, MISSION, CONFIG | dict(budget=39))
        self.assertFalse(self.log.exists())

    def test_abort(self):
        with (
            patch.object(lab, "Broker", Policy),
            patch.object(Policy, "ask", side_effect=OSError("private failure")),
        ):
            with self.assertRaises(OSError):
                lab.run(self.log, None, LOCK, MODEL, CONFIG, MISSION)
        self.assertNotIn("private failure", self.log.read_text())
        with self.assertRaises(Refused):
            lab.replay(self.log)

    def test_tampering(self):
        self.run_fake(self.log)
        for i, field in enumerate(
            ["receipt", "worker", "arm", "seed", "serial", "answer"]
        ):
            events = [
                json.loads(line)["event"] for line in self.log.read_bytes().splitlines()
            ][:-1]
            events[1][field] = None
            path = self.base / str(i)
            with Writer(path) as writer:
                for event in events:
                    writer.put(event)
                writer.commit()
            with self.subTest(field=field), self.assertRaises(Refused):
                lab.replay(path)

    def test_kit_not_inherited(self):
        with self.assertRaises(Refused):
            lab.validate_mission(self.open | dict(kit="(put 0 7)"))
        with self.assertRaises(Refused):
            lab.validate_mission(MISSION | dict(name="open", steps=self.open["steps"]))

    def test_rewritten_hidden_metrics(self):
        self.run_fake(self.log)
        events = [
            json.loads(line)["event"] for line in self.log.read_bytes().splitlines()
        ][:-1]
        target = next(row for row in events if row.get("arm") == "inherit")
        self.assertTrue(target["receipt"]["private_reused"])
        target["receipt"]["private_reused"] = []
        altered = self.base / "altered"
        with Writer(altered) as w:
            for row in events:
                w.put(row)
            w.commit()
        with self.assertRaises(Refused):
            lab.replay(altered)
