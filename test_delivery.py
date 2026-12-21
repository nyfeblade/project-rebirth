import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from genesis2 import experiments as lab
from genesis2 import projects, schedule
from genesis2.catalog import build
from genesis2.isolation import Refused
from genesis2.world import World
from test_experiments import LOCK, MODEL, Policy
from test_projects import total, RUNNING, scenario

CONFIG = dict(worlds=1, generations=1, workers=1, tries=2, budget=100, seed=13)


def mission():
    release = total()
    return projects.validate(
        dict(
            version=2,
            name="total",
            kit="(put 700 55)",
            steps=[dict(release, role="build", checks=[]), release],
        )
    )


def answer(program):
    return dict(raw=json.dumps(dict(program=program)))


class Builder(Policy):
    def ask(self, task, seed):
        return super().ask(task, seed) | answer(
            "0" if "0..35 ASCII" in task else RUNNING
        )


class DeliveryTests(unittest.TestCase):
    def test_bound(self):
        cfg = CONFIG | dict(workers=2, worlds=2, generations=2)
        self.assertEqual(schedule.reserve(cfg, mission()), 40)
        with self.assertRaises(Refused):
            schedule.reserve(cfg | dict(budget=39), mission())

    def test_visibility_maximum(self):
        stage: dict = dict(
            total(), objective="X" * 768, public=scenario((1, -2147483648)) * 16
        )
        state = World((2147483647,) * 4096, ("1",) * 4096)
        stage["checks"][0][0]["input"] = [987654]
        for version in range(1, 4):
            prompt = schedule.prompt(state, stage, "a" * 1500, version=version)
            self.assertLessEqual(len(prompt), 7168)
            self.assertIn(stage["objective"], prompt)
            self.assertNotIn("987654", prompt)
            self.assertIn("-2147483648", prompt)
            self.assertIn("partial", prompt.lower())

    def test_workers_and_matched_retry_scopes(self):
        prompts = []
        commits = []
        rows = []

        def ask(task, seed):
            prompts.append(task)
            if "0.." in task:
                return answer("0")
            if "600 values" in task:
                return answer(RUNNING)
            return answer("(do (put 600 73) (out 7))")

        def capture(w, i, state):
            commits.append(i)

        result = schedule.play(
            CONFIG | dict(workers=2), mission(), ask, rows.append, on_commit=capture
        )
        self.assertEqual(
            [r["arm"] for r in rows],
            [
                "build",
                "build",
                "build",
                "empty",
                "empty",
                "equipped",
                "equipped",
                "inherit",
            ],
        )
        self.assertEqual(commits, [1, 2, 3, 8])
        self.assertEqual(result[0].writers[0], "2")
        self.assertNotIn("700 values", prompts[3])
        self.assertIn("700 values", prompts[5])
        self.assertIn("scratch", prompts[1])
        self.assertEqual(rows[-1]["receipt"]["entry_reused"][0]["authors"], ["2"])
        self.assertEqual(
            {r["seed"] for r in rows[3:] if r["turn"] == 1}, {rows[3]["seed"]}
        )
        self.assertTrue(all(r["receipt"]["passed"] for r in rows if r["final"]))

    def test_retry_own_entry_is_not_inherited(self):
        data = mission()
        data["steps"] = data["steps"][1:]
        rows = []

        def ask(task, seed):
            if "ASCII" in task.split("Occupied cells")[-1]:
                return answer("0")
            return answer(f"(do {RUNNING} (out 5))")

        schedule.play(CONFIG, data, ask, rows.append)
        self.assertEqual(len(rows), 6)
        self.assertTrue(all(r["receipt"]["passed"] for r in rows if r["final"]))
        self.assertTrue(all(not r["receipt"]["entry_reused"] for r in rows))

    def test_private_result_cannot_change_any_prompt_or_world(self):
        previews = []
        for match in [True, False]:
            prompts = []
            rows = []

            def ask(task, seed):
                prompts.append((task, seed))
                return answer(RUNNING)

            obj = mission()
            if not match:
                obj["steps"][-1]["checks"][0][0]["expected"] = [31337]
            state = schedule.play(CONFIG | dict(generations=2), obj, ask, rows.append)
            self.assertEqual(len(rows), 8)
            self.assertIs(rows[-1]["receipt"]["passed"], match)
            previews.append((prompts, state))
        self.assertEqual(*previews)

    def test_checkpoint_only_shared_edits(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(lab, "Broker", Builder):
            path = Path(tmp) / "session"
            rows = []
            job = lab.run(path, None, LOCK, MODEL, CONFIG, mission(), rows.append)
            self.assertEqual(lab.replay(path).digest, job)
            for row in rows:
                if row["arm"] in ("inherit", "build"):
                    self.assertEqual(
                        lab.checkpoint(path, at=row["serial"])["snapshot"]["cells"][0],
                        40,
                    )
                else:
                    with self.assertRaises(Refused):
                        lab.checkpoint(path, at=row["serial"])
            child = Path(tmp) / "fork"
            lab.run(
                child,
                None,
                LOCK,
                MODEL,
                CONFIG,
                build("counter", 7),
                parent=lab.checkpoint(path),
            )
            self.assertTrue(lab.replay_world(child, parent_path=path).parent_verified)

    def test_prior_construction_excludes_own_retry_code(self):
        data = mission()
        data["steps"] = data["steps"][1:]
        rows = []

        def ask(task, seed):
            if "210 values" in task:
                return answer("(call 210)")
            return answer(f"(do {RUNNING} (store 210 0) (out 100))")

        schedule.play(CONFIG, data, ask, rows.append)
        self.assertEqual(len(rows), 6)
        for r in rows[1::2]:
            receipt = r["receipt"]
            self.assertTrue(receipt["passed"])
            self.assertEqual(receipt["calls"][0]["address"], 210)
            self.assertEqual(receipt["reused"], [])
