import unittest, json, io
from tempfile import TemporaryDirectory
from pathlib import Path
from contextlib import redirect_stdout
from unittest.mock import patch
from genesis2 import cli, opportunities as probes, experiments
from genesis2.isolation import Refused
from genesis2.world import World, equipped
from test_workflows import custom, work, SAVE
from test_workflow_run import Worker, CONFIG
from test_broker import LOCK, MODEL

CASES = Path(__file__).parent / "examples"
JOURNAL = CASES / "workflows" / "inherited-claude.jsonl"
PARENT = CASES / "native" / "creation-claude.jsonl"


class Opportunities(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.log = self.root / "log"
        self.enterContext(patch.object(cli, "Docker", side_effect=AssertionError))
        self.enterContext(patch.object(experiments, "Broker", Worker))

    def test_observed_failure_and_usable_code(self):
        old = JOURNAL.read_bytes()
        data = probes.assess(JOURNAL, parent=PARENT)
        self.assertEqual(data["ancestry"], "verified")
        self.assertEqual(data["arms"]["inherit"]["available"], 6)
        self.assertEqual(data["arms"]["inherit"]["passed"], 0)
        self.assertEqual(data["arms"]["inherit"]["used"], 0)
        self.assertEqual(data["arms"]["equipped"]["available"], 6)
        self.assertEqual(data["arms"]["empty"]["available"], 0)
        self.assertEqual(len(data["jobs"]), 18)
        for job in data["jobs"]:
            if job["arm"] == "empty":
                continue
            (suggestion,) = job["candidates"]
            self.assertTrue(suggestion["passed"])
            self.assertFalse(suggestion["used"])
            self.assertEqual(suggestion["source_bytes"], 10)
            identity = suggestion["origin"]
            if job["arm"] == "inherit":
                self.assertEqual(identity["address"], 100)
                self.assertTrue(identity["authors"][0].endswith(":1"))
            else:
                self.assertEqual(identity["authors"], ["kit"])
        self.assertEqual(old, JOURNAL.read_bytes())

    def test_actual_call_and_control(self):
        experiments.run(
            self.log,
            None,
            LOCK,
            MODEL,
            dict(CONFIG, worlds=2, generations=2, budget=32),
            custom(),
        )
        x = probes.assess(self.log, world=2, generation=2)
        self.assertEqual(
            x["arms"]["inherit"], dict(jobs=1, available=1, passed=1, used=1)
        )
        self.assertEqual(x["arms"]["equipped"]["used"], 1)
        self.assertEqual(x["arms"]["empty"]["passed"], 0)
        self.assertEqual(x["jobs"][0]["step"], 2)
        with self.assertRaises(Refused):
            probes.assess(self.log, generation=3)

    def test_private_failure_and_bounds(self):
        s = equipped("(do (store 2 (out 6)) (store 40 (/ 1 0)) " + SAVE + ")")
        self.assertEqual(probes.entries(s), [2, 40, 150])
        for address in (2, 40):
            self.assertFalse(probes.try_call(s, work(), address, [])["passed"])
        self.assertTrue(probes.try_call(s, work(), 150, [])["passed"])
        self.assertFalse(probes.try_call(s, dict(work(), limit=9), 150, [])["passed"])
        cells = list(s.cells)
        cells[149] = 1
        other = World(tuple(cells), s.writers)
        self.assertNotIn(150, probes.entries(other))
        self.assertTrue(probes.try_call(other, work(), 150, [])["passed"])

    def test_never_probe_unverified_or_dangerous_budget(self):
        experiments.run(self.log, None, LOCK, MODEL, CONFIG, custom())
        self.log.write_bytes(self.log.read_bytes() + b"extra")
        with patch.object(probes, "try_call", side_effect=AssertionError):
            with self.assertRaises(Refused):
                probes.assess(self.log)
            with self.assertRaises(Refused):
                probes.assess(CASES / "projects" / "invoice-claude.jsonl")
            with self.assertRaises(Refused):
                probes.assess(JOURNAL, parent=JOURNAL)
            for kw in [
                dict(entry=-1),
                dict(entry=4096),
                dict(entry=True),
                dict(world=0),
                dict(generation=False),
            ]:
                with self.assertRaises(Refused):
                    probes.assess(JOURNAL, **kw)
            for name in ("MAX_EVALUATIONS", "MAX_CANDIDATES"):
                with patch.object(probes, name, 1), self.assertRaises(Refused):
                    probes.assess(JOURNAL)

    def test_cli(self):
        out = io.StringIO()
        with redirect_stdout(out):
            cli.main(["--json", "opportunities", str(JOURNAL), "--entry", "100"])
        data = json.loads(out.getvalue())
        self.assertEqual(data["arms"]["equipped"]["available"], 0)
        self.assertEqual(data["arms"]["inherit"]["available"], 6)
        self.assertEqual(data["ancestry"], "unconfirmed")
        out = io.StringIO()
        with redirect_stdout(out):
            cli.main(["opportunities", str(JOURNAL)])
        self.assertIn("Hypothetical", out.getvalue())
