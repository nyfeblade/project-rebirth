import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from genesis2 import schedule, experiments as lab, cli, reports, timeline, workflows
from genesis2.isolation import Refused
from genesis2.machine import execute
from test_broker import LOCK, MODEL
from test_experiments import Policy
from test_workflows import custom, SAVE, PRODUCT, work, prep

CONFIG = dict(worlds=1, generations=1, workers=1, tries=2, budget=8, seed=5)


class Worker(Policy):
    def ask(self, task, seed):
        a = super().ask(task, seed)
        program = (
            SAVE
            if "Preparation turn" in task
            else "(call 150)"
            if "150.." in task
            else "(out 6)"
            if "Repair" in task
            else PRODUCT
        )
        return dict(a, raw=json.dumps({"program": program}))


class WorkflowRun(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.log = self.base / "a"
        self.lock = self.base / "lock"
        self.lock.write_text(json.dumps(LOCK))
        self.enterContext(patch.object(lab, "Broker", Worker))

    def invoke(self, *args):
        out = io.StringIO()
        with (
            redirect_stdout(out),
            patch.object(cli, "Docker", side_effect=AssertionError),
        ):
            cli.main(["--json", *map(str, args)])
        return json.loads(out.getvalue())

    def test_cli(self):
        self.assertEqual(self.invoke("catalog")["workflows"], list(workflows.CATALOG))
        args = ("run", self.lock, self.log, "--dry-run")
        a = self.invoke(*args, "--workflow", "orders", "--limit-bytes", 12)
        self.assertEqual(a["format"], "genesis-workflow-v1")
        self.assertEqual(a["max_calls"], 38)
        self.assertEqual(a["production_limits"], [12])
        job = self.base / "job"
        job.write_text(json.dumps(custom()))
        self.assertEqual(self.invoke(*args, "--custom", job)["max_calls"], 8)
        for choice in [
            ("--custom", job),
            ("--goal", "q"),
            ("--mission", "workshop"),
            ("--project", "edits"),
        ]:
            with self.assertRaises(Refused):
                self.invoke(*args, *choice, "--limit-bytes", 48)
        with self.assertRaises(Refused):
            self.invoke(*args, "--workflow", "rotation", "--limit-bytes", 4097)

    def test_reservation_seed_and_retry(self):
        cfg = dict(CONFIG, workers=3, worlds=2, budget=24)
        self.assertEqual(schedule.reserve(cfg, custom()), 24)
        with self.assertRaises(Refused):
            schedule.reserve(dict(cfg, budget=23), custom())
        tasks = []

        def ask(text, seed):
            tasks.append(text)
            return dict(
                raw=json.dumps(
                    dict(program=SAVE if "Preparation turn" in text else PRODUCT)
                )
            )

        rows = []
        schedule.play(cfg, custom(), ask, rows.append, version=3)
        self.assertEqual(len(rows), 18)
        for text, row in zip(tasks, rows):
            self.assertNotIn("-2", text)
            if row["arm"] == "prepare":
                self.assertIn("12 bytes", text)
                self.assertNotIn("150..", text) if row[
                    "worker"
                ] == 0 else self.assertIn("150..", text)
            else:
                self.assertIn("12 bytes", text)
                self.assertEqual("150.." in text, row["arm"] != "empty")
                if row["turn"] == 2:
                    self.assertIn("maximum 12", text)
        for i in range(2):
            self.assertEqual(
                len({r["seed"] for r in rows if r["world"] == i and r["turn"] == 2}), 1
            )

    def test_full_cost_and_branch(self):
        lab.run(self.log, None, LOCK, MODEL, CONFIG, custom())
        rows = []
        stats = reports.summarize(self.log, observe=rows.append)
        self.assertEqual(stats["calls"], 5)
        self.assertIsNone(stats["arms"]["prepare"]["passed"])
        self.assertEqual(stats["token_cost_with_training"], 242)
        costs = stats["workflow_cost"]
        self.assertEqual(costs["inherit"]["source_bytes"], len(SAVE) + 10)
        self.assertEqual(costs["inherit"]["tokens"], 242)
        self.assertEqual(costs["equipped"]["source_bytes"], len(SAVE) + 10)
        self.assertEqual(
            costs["equipped"]["public_fuel"],
            execute(SAVE)["fuel"] + stats["arms"]["equipped"]["public_fuel"],
        )
        self.assertEqual(costs["kit"]["source_bytes"], len(SAVE))
        self.assertEqual(costs["inherit"]["writes"], len(PRODUCT) + 1)
        self.assertEqual(costs["equipped"]["writes"], len(PRODUCT) + 1)
        self.assertEqual(costs["empty"]["writes"], 0)
        self.assertFalse(costs["prior_investment_unknown"])
        empty = stats["arms"]["empty"]
        self.assertEqual(empty["over_limit"], 1)
        self.assertEqual(empty["source_bytes"], len(PRODUCT) + 7)
        self.assertEqual(
            empty["wire_bytes"],
            sum(len(r["answer"]["raw"]) for r in rows if r["arm"] == "empty"),
        )
        self.assertEqual(stats["paired"]["empty"]["wins"], 1)
        self.assertEqual(stats["arms"]["inherit"]["private_prior_calls"], 2)
        self.assertEqual(stats["arms"]["equipped"]["commits"], 0)
        view = timeline.collect(self.log)
        self.assertEqual(view["events"][1]["task"]["expected"], [6])
        self.assertEqual(view["events"][1]["limit"], 12)
        self.assertNotIn("checks", view["events"][1]["task"])
        for row in rows:
            if row["arm"] == "inherit":
                parent = lab.checkpoint(self.log, 0, row["serial"])
            elif row["arm"] != "prepare":
                with self.assertRaises(Refused):
                    lab.checkpoint(self.log, 0, row["serial"])
        child = self.base / "b"
        lab.run(
            child,
            None,
            LOCK,
            MODEL,
            CONFIG,
            dict(custom(), steps=[work()]),
            parent=parent,
        )
        self.assertTrue(
            reports.summarize(child, self.log)["workflow_cost"][
                "prior_investment_unknown"
            ]
        )
        self.log.write_bytes(self.log.read_bytes() + b"bad\n")
        with self.assertRaises(Refused):
            lab.checkpoint(self.log, 0, 1)

    def test_private_outcomes_never_affect_subsequent_decisions(self):
        def run(n):
            job = custom()
            job["steps"] = [
                dict(
                    work(),
                    limit=100,
                    checks=[
                        dict(input=[n], expected=[n]),
                        dict(input=[987], expected=[6] if n == 7 else [9]),
                    ],
                ),
                prep(),
                work(),
            ]
            texts = []

            def ask(task, seed):
                texts.append((task, seed))
                return dict(
                    raw=json.dumps(
                        dict(
                            program="(do (put 600 9) (out (if (= (in 0) 7) 7 6)))"
                            if "100 bytes" in task
                            else "0"
                        )
                    )
                )

            rows = []
            worlds = schedule.play(
                dict(CONFIG, budget=14), lab.validate_mission(job), ask, rows.append
            )
            self.assertEqual(worlds[0].cells[600], 9)
            self.assertIn("600 values [9]", texts[3][0])
            return texts, worlds, rows[0]["receipt"]["passed"]

        a, b = run(7), run(8)
        self.assertNotEqual(a[2], b[2])
        self.assertEqual(a[:2], b[:2])

    def test_operator_cost_view(self):
        lab.run(self.log, None, LOCK, MODEL, CONFIG, custom())
        buf = io.StringIO()
        with redirect_stdout(buf):
            cli.main(["verify", str(self.log)])
        text = buf.getvalue()
        self.assertIn("Including preparation", text)
        self.assertIn("Operator kit", text)
        self.assertIn("1 over limit", text)
        html = self.base / "trial.html"
        self.invoke("report", self.log, html)
        self.assertIn("workflow_cost", html.read_text())
        self.assertIn("e.source_bytes", html.read_text())

    def test_malformed_raw_encoding_refused(self):
        from genesis2.world import World

        with self.assertRaises(Refused):
            workflows.perform(World(), work(), chr(0xDFFF), "1", "inherit")

    def test_worst_case_prompt(self):
        from genesis2.world import World

        s = World(cells=(-2147483648,) * 4096)
        cfg = dict(CONFIG, tries=2, budget=188)
        huge = dict(objective="z" * 768, input=[-2147483648] * 32)
        mission = custom()
        stages = [dict(prep(), **huge)] + [
            dict(
                work(),
                expected=[-2147483648] * 32,
                limit=4096,
                checks=[
                    dict(input=[i * 2], expected=[1]),
                    dict(input=[i * 2 + 1], expected=[42]),
                ],
                **huge,
            )
            for i in range(31)
        ]
        mission["steps"] = stages
        lab.validate_mission(mission)
        for stage in stages[:2]:
            text = schedule.prompt(s, stage, "x" * 900, version=3, upcoming=[4096] * 31)
            self.assertLessEqual(len(text), 7168)
        self.assertEqual(schedule.reserve(cfg, mission), 188)
