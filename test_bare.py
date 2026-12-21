from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json
import re
from genesis2 import (
    cli,
    stream,
    stream_score,
    stream_core,
    evidence,
    machine,
    stream_bare,
)
from genesis2.isolation import Refused
from genesis2.world import World
from test_stream import LOCK, Client, raw
from test_stream_repairs import PLAN, FIRST, BAD, LAST, header


class Bare(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / "stream"
        self.client = Client([raw(p) for p in (FIRST, BAD, "(if 1 2)", LAST)])
        self.factory = self.enterContext(
            patch.object(stream, "Broker", return_value=self.client)
        )

    def test_no_examples(self):
        meta = header(bare=True)
        self.assertEqual(meta["prompt_version"], 4)
        self.assertIs(meta["config"]["bare"], True)
        digest = stream.run(self.path, None, meta)
        self.factory.assert_called_once()
        self.assertEqual(len(self.client.prompts), 4)
        text = self.client.prompts[0][0]
        self.assertIn("Emit the last item.", text)
        self.assertIn("[1, 2]", text)
        self.assertNotIn("[7]", text)
        for word in [
            "fourth",
            "(in 0)",
            "(put 70",
            "(store 100",
            "(call 100",
            "install",
            "direct answer",
            "batch",
            "strategy",
            "example",
            "git",
            "once =",
        ]:
            self.assertNotIn(word, text.lower())
        for op in [*machine._ARITY, "do"]:
            self.assertRegex(text, r"\(" + re.escape(op) + r"[ )]")
        self.assertIn("input index out of range", self.client.prompts[1][0])
        self.assertIn(BAD, self.client.prompts[2][0])
        self.assertIn("wrong argument count", self.client.prompts[3][0])
        self.assertNotIn("Repair the program", self.client.prompts[3][0])
        self.assertEqual(stream.replay(self.path).digest, digest)

    def test_relabel(self):
        meta = header(bare=True)
        stream.run(self.path, None, meta)
        target = self.root / "relabeled"
        rows = [json.loads(s)["event"] for s in self.path.read_text().splitlines()]
        rows[0] = header()
        with evidence.Writer(target) as writer:
            for event in rows[:-1]:
                writer.put(event)
            writer.commit()
        with self.assertRaises(Refused):
            stream.replay(target)

    def test_malformed(self):
        for value in [None, 0, 1, "true"]:
            with self.assertRaises(Refused):
                header(bare=value)
        with self.assertRaises(Refused):
            header(bare=True, order="once-first")
        original = header()
        original["config"]["bare"] = False
        with self.assertRaises(Refused):
            stream.run(self.path, None, original)
        self.factory.assert_not_called()

    def test_limit(self):
        world = World(cells=(-2147483648,) * 4096, writers=("1",) * 4096)
        task = dict(remaining=256, goal="y" * 768, input=[-2147483648] * 32)
        for manual in [False, True]:
            body = stream_bare.prompt(
                task, stream_core.State(world, 4095), "z" * 160, manual
            )
            self.assertIn("y" * 768, body)
            self.assertLessEqual(len(body.encode()) + 1001, 7168)

    def test_pair(self):
        runs = []
        for name, bare, manual in [
            ("A", True, False),
            ("B", True, True),
            ("C", False, True),
        ]:
            path = self.root / name
            self.factory.return_value = Client([raw("(out 1)")] * 3)
            stream.run(path, None, header(bare=bare, manual=manual, repairs=0))
            runs.append(path)
        sheet = dict(version=1, plan=PLAN, outputs=[[2], [7], [8]])
        result = stream_score.score(runs[0], sheet, runs[1])
        self.assertEqual(result["runs"][0]["prompt_version"], 4)
        with self.assertRaises(Refused):
            stream_score.score(runs[0], sheet, runs[2])

    def test_cli(self):
        lock = self.root / "lock"
        plan = self.root / "plan"
        evidence.write_object(lock, LOCK)
        evidence.write_object(plan, PLAN)
        args = [
            "stream",
            str(lock),
            str(plan),
            str(self.path),
            "--bare",
            "--repairs",
            "2",
            "--dry-run",
        ]
        out = StringIO()
        with redirect_stdout(out):
            cli.main(["--json", *args])
            with self.assertRaises(Refused):
                cli.main([*args, "--manual", "--plan-first", "once-first"])
        data = json.loads(out.getvalue())
        self.assertEqual(data["max_calls"], 9)
        self.assertTrue(data["bare"])
        self.assertEqual(data["prompt_version"], 4)
        self.assertFalse(self.path.exists())
        self.factory.assert_not_called()

    def test_public_disclosure(self):
        self.factory.return_value = Client([raw("(out 1)")] * 3)
        stream.run(self.path, None, header(bare=True, manual=True, repairs=0))
        sheet = dict(version=1, plan=PLAN, outputs=[[2], [7], [8]])
        result = stream_score.score(self.path, sheet)
        self.assertIs(result["runs"][0]["bare"], True)
        for display in [
            lambda: stream_score.display(result),
            lambda: cli.main(["verify", str(self.path)]),
        ]:
            out = StringIO()
            with redirect_stdout(out):
                display()
            self.assertIn("Bare reference", out.getvalue())

    def test_invalid_draft(self):
        self.factory.return_value = Client(["RAW PRIVATE"] + [raw("(out 2)")] * 3)
        stream.run(self.path, None, header(bare=True, manual=True, repairs=1))
        prompts = self.factory.return_value.prompts
        self.assertEqual(len(prompts), 4)
        self.assertNotIn("RAW PRIVATE", prompts[1][0])
        self.assertNotIn("Prior source", prompts[1][0])
        self.assertNotIn("Prior attempt", prompts[2][0])
        self.assertNotIn("active code address", prompts[0][0])

    def test_standard_cannot_be_relabeled_bare(self):
        stream.run(self.path, None, header())
        rows = [json.loads(s)["event"] for s in self.path.read_text().splitlines()]
        target = self.root / "false_bare"
        with evidence.Writer(target) as writer:
            writer.put(header(bare=True))
            for event in rows[1:-1]:
                writer.put(event)
            writer.commit()
        with self.assertRaises(Refused):
            stream.replay(target)
