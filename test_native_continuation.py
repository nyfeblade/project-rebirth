import io
import json
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from genesis2 import cli, interactive, experiments, reports
from genesis2.evidence import Writer
from genesis2.isolation import Refused
from test_broker import LOCK, MODEL
from test_interactive import CONF
import test_interactive

BASE = Path(__file__).resolve().parent / "examples"
PARENT = BASE / "native" / "creation-claude.jsonl"
PROJECT = BASE / "projects" / "invoice-claude.jsonl"
QUEUE: dict = dict(
    version=1,
    tasks=[
        dict(goal="First assignment.", input=[19, 2]),
        dict(goal="Second assignment.", input=[14251]),
        dict(goal="Third assignment.", input=[3332]),
    ],
)


class Continuation(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.log = self.folder / "result"
        self.lock = self.folder / "lock"
        self.lock.write_text(json.dumps(LOCK))
        self.queue = self.folder / "queue"
        self.queue.write_text(json.dumps(QUEUE))
        self.client = test_interactive.Interactive()
        self.client.setUp()
        self.addCleanup(self.client.doCleanups)
        self.docker = self.enterContext(patch.object(cli, "Docker"))

    def invoke(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            cli.main(["--json", *map(str, args)])
        return json.loads(out.getvalue())

    def test_tools_source_and_verification(self):
        r = self.invoke(
            "tools",
            self.lock,
            self.log,
            "--source",
            PROJECT,
            "--at",
            1,
            "--goal",
            "Extend.",
        )
        self.assertEqual(r["ancestry"], "verified")
        self.assertEqual(r["format"], "genesis-tools-v2")
        self.assertEqual(r["parent"]["at"], 1)
        self.assertIn("(* x0 x1)", self.client.provider.ask.call_args_list[0].args[0])
        world = experiments.replay_world(self.log).worlds[0]
        self.assertEqual(world.writers[0], r["parent"]["digest"] + ":1")
        self.assertEqual(world.writers[100], "1")
        self.assertEqual(self.invoke("verify", self.log)["ancestry"], "unconfirmed")
        self.assertEqual(self.invoke("verify", self.log, "--parent", PROJECT), r)
        with self.assertRaises(Refused):
            self.invoke("verify", self.log, "--parent", PARENT)

    def test_queue(self):
        r = self.invoke(
            "tools",
            self.lock,
            self.log,
            "--queue",
            self.queue,
            "--source",
            PARENT,
            "--at",
            1,
        )
        self.assertEqual(r["calls"], 3)
        self.assertEqual(r["ancestry"], "verified")
        self.assertEqual(r["config"]["queue"], QUEUE)
        self.assertIsNone(r["arms"]["open"]["passed"])
        p1, p2, p3 = [c.args[0] for c in self.client.provider.ask.call_args_list]
        self.assertIn("First assignment.", p1)
        self.assertNotIn("14251", p1)
        self.assertNotIn("Second assignment.", p1)
        self.assertNotIn("Third assignment.", p2)
        self.assertIn("Second assignment.", p2)
        self.assertIn("14251", p2)
        self.assertIn("Third assignment.", p3)
        self.assertNotIn("First assignment.", p3)
        self.assertNotIn(r["parent"]["digest"], p1)
        self.assertIn("(* x0 x1)", p1)
        self.assertIn("division by zero", p3)
        self.assertEqual(
            self.invoke("inspect", self.log)["details"][-1]["output"], [3335]
        )
        self.assertEqual(
            experiments.checkpoint(self.log, at=3)["snapshot"]["cells"][100], 40
        )

    def test_preserve_legacy(self):
        self.assertEqual(reports.summarize(PARENT)["format"], "genesis-tools-v1")
        self.assertEqual(
            self.invoke("tools", self.lock, self.log, "--goal", "Work.")["format"],
            "genesis-tools-v1",
        )
        with self.assertRaises(Refused):
            self.invoke("verify", self.log, "--parent", PARENT)

    def test_invalid_queue_and_sources(self):
        for flags in [
            ("--at", 1),
            ("--world", 2),
            ("--input", "[]"),
            ("--steps", 3),
            ("--source", PROJECT, "--at", 2),
        ]:
            with self.subTest(flags=flags), self.assertRaises(Refused):
                self.invoke("tools", self.lock, self.log, "--queue", self.queue, *flags)
        for invalid in [
            QUEUE | dict(version=True),
            QUEUE | dict(extra="x"),
            QUEUE | dict(tasks=[]),
            QUEUE | dict(tasks=QUEUE["tasks"] * 4),
            QUEUE | dict(tasks=[dict(goal="abc", input=[False])]),
            QUEUE | dict(tasks=[dict(goal="abc", input=[], checks=[])]),
            QUEUE | dict(tasks=[False]),
        ]:
            self.queue.write_text(json.dumps(invalid))
            with self.assertRaises(Refused):
                self.invoke("tools", self.lock, self.log, "--queue", self.queue)
        self.docker.assert_not_called()
        self.assertFalse(self.log.exists())

    def test_queue_dry_run(self):
        r = self.invoke(
            "tools", self.lock, self.log, "--queue", self.queue, "--dry-run"
        )
        self.assertEqual((r["max_calls"], r["format"]), (3, "genesis-tools-v2"))
        self.assertFalse(self.log.exists())
        self.docker.assert_not_called()

    def test_rehashed(self):
        self.invoke(
            "tools", self.lock, self.log, "--queue", self.queue, "--source", PARENT
        )
        rows = [
            json.loads(line)["event"] for line in self.log.read_text().splitlines()
        ][:-1]
        for change in [
            dict(format=interactive.FORMAT),
            dict(parent=None),
            dict(config=CONF),
            dict(config=rows[0]["config"] | dict(steps=2)),
            dict(
                config=rows[0]["config"]
                | dict(queue=QUEUE | dict(tasks=list(reversed(QUEUE["tasks"]))))
            ),
        ]:
            dest = self.folder / "altered"
            with Writer(dest) as w:
                w.put(rows[0] | change)
                for item in rows[1:]:
                    w.put(item)
                w.commit()
            with self.assertRaises(Refused):
                experiments.replay_world(dest)
            dest.unlink()

    def test_reject_malformed_parent(self):
        with self.assertRaises(Refused):
            interactive.run(self.log, None, LOCK, MODEL, parent={}, **CONF)
        self.assertFalse(self.log.exists())
        self.client.session.assert_not_called()
