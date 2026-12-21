"""Repair retries the same request, never a successful but incorrect output."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from genesis2 import stream, evidence
from genesis2.isolation import Refused
from test_stream import Client, LOCK, MODEL, raw
from test_planned_stream import Planner, BATCH

PLAN = dict(
    version=1,
    name="retry",
    blocks=[dict(goal="Emit the last item.", inputs=[[1, 2], [7], [8]])],
)
FIRST = "(store 100 (do (put 1 1) (out (in 1))))"
BAD = "(do (put 30 9) (store 200 (do (put 20 8) (out (in 2)))))"
LAST = "(store 300 (out (in (- (size) 1))))"


def header(**kwargs):
    args = dict(manual=False, seed=13, repairs=2)
    args.update(kwargs)
    return stream.header(LOCK, MODEL, PLAN, **args)


class Repairs(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / "run"
        self.code = Client(list(map(raw, [FIRST, BAD, "(if 1 2)", LAST])))
        self.planner = Planner([BATCH])
        self.factory = self.enterContext(patch.object(stream, "Broker"))
        self.factory.side_effect = lambda *a, **k: (
            self.planner if k.get("mode") == "strategy" else self.code
        )

    def entries(self):
        return [json.loads(v)["event"] for v in self.path.read_bytes().splitlines()]

    def launch(self, **kwargs):
        rows = []
        given = header(**kwargs)
        stamp = stream.run(self.path, None, given, observe=rows.append)
        checked = []
        result = stream.replay(self.path, checked.append)
        self.assertEqual(result.digest, stamp)
        self.assertEqual(checked, rows)
        self.assertEqual(result.header, given)
        return rows, result

    def test_nested_repair(self):
        rows, result = self.launch(order="once-first")
        self.assertEqual(result.header["prompt_version"], 3)
        self.assertEqual(self.factory.call_args_list[0].kwargs["budget"], 9)
        self.assertEqual([seed for _, seed in self.planner.prompts], [16])
        self.assertEqual([seed for _, seed in self.code.prompts], [13, 14, 19, 20])
        self.assertEqual(
            [v["route"] for v in rows], ["install", "install", "automatic"]
        )
        self.assertEqual([v["receipt"]["output"] for v in rows], [[2], [7], [8]])
        middle = rows[1]
        self.assertEqual(middle["prior"], 100)
        self.assertEqual(middle["handler"], 300)
        self.assertEqual(
            [p["kind"] for p in middle["parts"]],
            ["automatic", "model", "activate", "model", "model", "activate"],
        )
        self.assertEqual(
            [p["retained"] for p in middle["parts"]], [False] * 4 + [True] * 2
        )
        self.assertEqual(len(middle["drafts"]), 2)
        self.assertEqual([v["seed"] for v in middle["drafts"]], [14, 19])
        self.assertEqual(middle["seed"], 20)
        self.assertEqual(
            middle["receipt"]["fuel"], sum(p["fuel"] for p in middle["parts"])
        )
        self.assertEqual(middle["receipt"]["public_fuel"], middle["receipt"]["fuel"])
        self.assertEqual(
            [c["address"] for c in middle["receipt"]["calls"]], [100, 200, 300]
        )
        self.assertFalse(middle["receipt"]["reused"])
        self.assertEqual(rows[-1]["receipt"]["reused"][0]["address"], 300)
        world = result.worlds[0]
        self.assertEqual([world.cells[i] for i in [20, 30, 200]], [0, 0, 0])
        self.assertEqual(world.writers[1], "1")
        self.assertEqual(self.entries()[-2]["calls"], 5)
        self.assertIn("input index out of range", self.code.prompts[2][0])
        self.assertIn("if expects 3", self.code.prompts[3][0])
        self.assertIn("(if 1 2)", self.code.prompts[3][0])
        self.assertIn("Install a program", self.code.prompts[3][0])
        self.assertNotIn("[8]", self.code.prompts[3][0])

    def test_wrong_does_not_retry(self):
        self.code = Client([raw("(out 6)")] * 3)
        rows, _ = self.launch(manual=True)
        self.assertEqual([r["drafts"] for r in rows], [[], [], []])
        self.assertEqual(self.code.requests, 3)
        self.assertEqual(self.planner.requests, 0)

    def test_invalid_envelope(self):
        self.code = Client(
            ["private canary", raw("(out 6)"), raw("(out 7)"), raw("(out 8)")]
        )
        rows, _ = self.launch(manual=True)
        self.assertEqual([len(r["drafts"]) for r in rows], [1, 0, 0])
        self.assertNotIn("private canary", self.code.prompts[1][0])
        self.assertNotIn("repair", self.code.prompts[2][0].lower())
        self.assertIn("JSON", self.code.prompts[1][0])

    def test_exhausted(self):
        self.code = Client([raw("(put 7 6)")] * 9)
        rows, result = self.launch(manual=True)
        self.assertEqual(self.code.requests, 9)
        self.assertEqual(len({s for _, s in self.code.prompts}), 9)
        for r in rows:
            self.assertEqual(r["route"], "failed")
            self.assertEqual(len(r["parts"]), 3)
            self.assertEqual(len(r["drafts"]), 2)
        self.assertEqual(result.worlds[0].cells[7], 0)

    def test_reservation(self):
        for bad in [-1, True, False, 1.0, 3, "2", None]:
            with self.assertRaises(Refused):
                header(repairs=bad)
        header(seed=2**31 - 9)
        with self.assertRaises(Refused):
            header(seed=2**31 - 8)
        for manual in (True, False):
            h = header(order="once-first", manual=manual, seed=2**31 - 10)
            self.assertEqual(h["config"]["repairs"], 2)
            with self.assertRaises(Refused):
                header(order="once-first", manual=manual, seed=2**31 - 9)
        self.assertEqual(header(repairs=0)["prompt_version"], 1)
        self.assertEqual(header(order="batch-first", repairs=0)["prompt_version"], 2)
        with self.assertRaises(Refused):
            stream.run(self.path, None, header() | dict(prompt_version=1))
        self.factory.assert_not_called()

    def test_rechained(self):
        self.launch()
        valid = self.entries()[:-1]
        # Header, installation, two failed drafts, replacement, delivery, footer.
        self.assertEqual(len(valid), 7)
        for i, edit in [
            (0, dict(config=header(repairs=1)["config"])),
            (2, None),
            (3, None),
            (2, dict(retry=False)),
            (3, dict(attempt=True)),
            (3, dict(seed=14)),
            (3, dict(prior=100)),
            (2, dict(parts=[])),
            (3, dict(answer=valid[3]["answer"] | dict(task_sha256="0" * 64))),
            (4, dict(answer=valid[3]["answer"])),
            (4, dict(attempt=1)),
            (5, dict(retry=True)),
            (6, dict(calls=2)),
        ]:
            contents = deepcopy(valid)
            if edit is None:
                contents.pop(i)
            else:
                contents[i].update(edit)
            path = self.root / "other"
            with evidence.Writer(path) as f:
                for event in contents:
                    f.put(event)
                f.commit()
            with self.subTest(i=i, edit=edit), self.assertRaises(Refused):
                stream.replay(path)
            path.unlink()

    def test_transport_stop(self):
        self.code = Client([raw("(out (in 500))"), Refused("stopped"), raw("(out 1)")])
        with self.assertRaisesRegex(Refused, "stopped"):
            stream.run(self.path, None, header())
        records = self.entries()
        self.assertTrue(records[1]["retry"])
        self.assertEqual(records[-2]["attempts"], 2)
        self.assertEqual(records[-2]["unconfirmed"], self.code.last_usage)
        self.assertEqual(self.code.requests, 2)
        with self.assertRaises(Refused):
            stream.replay(self.path)

    def test_public_size_and_validity(self):
        from genesis2 import stream_core, stream_repairs, strategies, broker
        from genesis2.world import World

        state = stream_core.State(World(tuple([49] * 4096), tuple(["1"] * 4096)), 4095)
        task = dict(goal="p" * 768, input=[-(2**31)] * 32, remaining=256)
        public = stream.prompt(
            strategies.advise(task, "batch"), state, "e" * 160, False
        )
        for value in (
            "a" * 4096,
            "a" * 4097,
            "bad\nCANARY",
            "\x00CANARY",
            "\u2603CANARY",
        ):
            event = dict(
                receipt=dict(error="input index out of range"),
                parts=[dict(kind="model")],
                answer=dict(raw=raw(value), output=512),
            )
            note = stream_repairs.note(event)
            self.assertLessEqual(len(note), 1000)
            self.assertNotIn("CANARY", note)
            broker.validate_task(public + "\n" + note)

    def test_diagnostic_trimming(self):
        for number, source in enumerate(
            ("(put 7 9) ", "(if 1 2)".ljust(4096), "(if 1 2)".ljust(500) + "0")
        ):
            self.path = self.root / f"trailing-{number}"
            self.code = Client(
                [raw(source), raw("(out 2)"), raw("(out 7)"), raw("(out 8)")]
            )
            rows, _ = self.launch(manual=True, repairs=1)
            self.assertEqual(rows[0]["drafts"][0]["answer"]["raw"], raw(source))
            self.assertEqual(rows[0]["receipt"]["output"], [2])
