"""The model may alternate unfinished jobs. Only the selected input is active."""

from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from genesis2 import agenda, cli, experiments, interactive as t, reports, timeline
from genesis2.broker import text_id
from genesis2.evidence import Writer, write_object
from genesis2.isolation import Refused
from genesis2.transport import encode
from genesis2.world import World
from provider import Provider
from test_broker import LOCK, MODEL
import test_directed_session as fake
from test_provider import TAGS, CHAT, reply

QUEUE: dict = dict(
    version=1,
    tasks=[
        dict(goal="First job", input=[8]),
        dict(goal="Second job", input=[-42]),
        dict(goal="Third job", input=[777]),
    ],
)
CONFIG = dict(queue=QUEUE, seed=11, steps=10, choose_order=True)
ACTIONS = [
    (3, "(store 500 (out (in 0)))", False),
    (1, "(call 500)", True),
    (2, "(do (put 500 0) (/ 1 0))", True),
    (3, "(call 500)", True),
    (2, "(call 500)", True),
]


def choice(task, program, finish):
    return dict(
        raw=json.dumps(dict(task=task, program=program, finish=finish)),
        input=2,
        output=7,
        seconds=0.0,
    )


class Board(unittest.TestCase):
    def test_choices(self):
        state = agenda.Session(CONFIG, World(), 3)
        events = []
        for index, (data, available) in enumerate(
            zip(ACTIONS, [(1, 2, 3), (1, 2, 3), (2, 3), (2, 3), (2,)])
        ):
            self.assertFalse(state.done)
            self.assertEqual(state.choices, available)
            text = state.task()
            self.assertEqual("First job" in text, 1 in available)
            event, value = state.accept(choice(*data))
            self.assertEqual(event["seed"], 11 + index)
            self.assertEqual(event["task_sha256"], text_id(text))
            self.assertEqual(event["receipt"]["output"], value["output"])
            events.append(event)
        self.assertTrue(state.done)
        self.assertEqual(
            [r["receipt"]["output"] for r in events], [[], [8], [], [777], [-42]]
        )
        self.assertEqual(
            [r["advanced"] for r in events], [False, True, False, True, True]
        )
        self.assertEqual([r["turn"] for r in events], [1, 1, 1, 2, 2])
        self.assertEqual(events[-1]["receipt"]["reused"][0]["authors"], ["1"])
        self.assertEqual(state.summary()["order"], [3, 1, 2, 3, 2])
        self.assertEqual(state.summary()["completed"], [1, 3, 2])
        with self.assertRaises(Refused):
            state.task()
        with self.assertRaises(Refused):
            state.accept(choice(*ACTIONS[0]))

    def test_bad_choice(self):
        state = agenda.Session(CONFIG, World(), 1)
        state.accept(choice(1, "0", True))
        for value in (True, 1, 2.0, 0, 4, -1, None, "2"):
            with self.subTest(value=value), self.assertRaises(Refused):
                state.accept(choice(value, "(put 0 9)", True))
        self.assertEqual(state.used, 1)
        self.assertEqual(state.world.cells[0], 0)
        for raw in (
            "{}",
            '{"task":2,"task":3,"program":"0","finish":true}',
            '{"task":2,"program":"0","finish":1}',
            '{"task":2,"program":"0","finish":true,"extra":0}',
        ):
            with self.assertRaises(Refused):
                state.accept(choice(2, "0", False) | dict(raw=raw))

    def test_session_limits(self):
        for change in (
            dict(steps=2),
            dict(steps=True),
            dict(seed=-1),
            dict(steps=11),
            dict(choose_order=1),
            dict(self_direction=True),
            dict(queue=dict(version=1, tasks=QUEUE["tasks"][:1])),
        ):
            with self.subTest(change=change), self.assertRaises(Refused):
                agenda.Session(CONFIG | change, World(), 1)

    def test_prompt_bounds(self):
        dense = World(tuple([-2147483648] * 4096), tuple(["1"] * 4096))
        for version in (1, 2, 3):
            queue = deepcopy(QUEUE)
            for item in queue["tasks"]:
                item["goal"] = "a" * 740
            with self.assertRaises(Refused):
                agenda.Session(CONFIG | dict(queue=queue), dense, version)
            queue["tasks"][2]["goal"] = "test"
            state = agenda.Session(CONFIG | dict(queue=queue), dense, version)
            for i in range(10):
                self.assertLessEqual(len(state.task().encode()), 7168)
                state.accept(choice(1, "(" * 4096, True))
            self.assertEqual(state.summary()["reason"], "limit")
            self.assertEqual(state.summary()["unstarted"], 2)

    def test_schema(self):
        with patch("provider.HTTPConnection") as http:
            conn = http.return_value
            conn.getresponse.side_effect = [reply(v) for v in (TAGS, TAGS, CHAT, TAGS)]
            p = Provider(MODEL)
            for bad in (None, (), (True,), (1.0,), (11,), (0,), (2, 2)):
                with self.assertRaises(ValueError):
                    p.ask("job", 5, mode="choice", choices=bad)
            p.ask("job", 5, mode="choice", choices=(2, 3))
            body = json.loads(conn.request.call_args_list[2].kwargs["body"])
            self.assertEqual(
                body["format"]["properties"]["task"], dict(type="integer", enum=[2, 3])
            )
            self.assertEqual(
                set(body["format"]["required"]), {"task", "program", "finish"}
            )
            self.assertFalse(body["format"]["additionalProperties"])


class Study(unittest.TestCase):
    def setUp(self):
        case = fake.DirectedSession()
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.client = case.client
        self.provider = case.provider
        self.path = case.log

    def study(self, actions=ACTIONS, **updates):
        config = CONFIG | updates
        wire = self.client.wire
        wire.reset_mock()

        def frames():
            first = wire.send.call_args_list[0].args[0]
            self.assertEqual(first["op"], "directed")
            for i, (n, p, f) in enumerate(actions, 1):
                yield dict(kind="infer", index=i, task=text_id(first["task"]))
                yield dict(kind="call", index=i, program=p)
                frame = wire.send.call_args.args[0]
                yield dict(
                    kind="returned",
                    index=i,
                    sha256=text_id(encode(frame["value"]).decode()),
                )
                if frame.get("end") or i == config["steps"]:
                    break
            yield dict(kind="done", steps=i)

        wire.read.side_effect = frames()
        self.provider.ask.side_effect = [choice(*a) for a in actions]
        return t.run(self.path, None, LOCK, MODEL, version=3, **config)

    def test_replay(self):
        sig = self.study()
        self.assertEqual(
            [call.kwargs for call in self.provider.ask.call_args_list],
            [
                dict(mode="choice", choices=values)
                for values in [(1, 2, 3), (1, 2, 3), (2, 3), (2, 3), (2,)]
            ],
        )
        summary = reports.summarize(self.path)
        self.assertEqual(summary["format"], "genesis-tools-v4")
        self.assertEqual(summary["session"]["order"], [3, 1, 2, 3, 2])
        self.assertEqual(summary["digest"], sig)
        self.assertIsNone(summary["arms"]["open"]["passed"])
        events = timeline.collect(self.path)["events"]
        self.assertEqual(
            [e["task"]["input"][0] for e in events], [777, 8, -42, 777, -42]
        )
        cp = experiments.checkpoint(self.path, 0, 1)
        src = self.path
        self.path = self.path.with_name("child")
        self.study(actions=[(n, "(call 500)", True) for n in (2, 3, 1)], parent=cp)
        rows = []
        child = experiments.replay_world(self.path, rows.append, parent_path=src)
        self.assertTrue(child.parent_verified)
        self.assertEqual(rows[0]["receipt"]["reused"][0]["authors"], [sig + ":1"])

    def test_invalid_before_dispatch(self):
        with self.assertRaises(Refused):
            self.study(actions=[(1, "0", True), (1, "(put 0 7)", False)])
        kinds = [c.args[0]["kind"] for c in self.client.wire.send.call_args_list[1:]]
        self.assertEqual(kinds, ["dispatch", "observation"])
        with self.assertRaises(Refused):
            t.replay(self.path)

    def test_rehashed_edits(self):
        self.study()
        original = [
            json.loads(line)["event"] for line in self.path.read_text().splitlines()
        ][:-1]
        for index, delta in [
            (0, dict(format="genesis-tools-v3")),
            (1, dict(step=0)),
            (2, dict(advanced=False)),
            (-1, dict(summary={})),
        ]:
            events = deepcopy(original)
            events[index].update(delta)
            edited = self.path.with_name(f"edited{index}")
            with Writer(edited) as w:
                for event in events:
                    w.put(event)
                w.commit()
            with self.assertRaises(Refused):
                experiments.replay_world(edited)

    def test_cli(self):
        lock = self.path.with_name("lock")
        queue = self.path.with_name("queue")
        write_object(lock, LOCK)
        write_object(queue, QUEUE)
        args = ["tools", str(lock), str(self.path), "--choose-order", "--dry-run"]

        def parse(*end):
            return cli.dispatch(cli.parser().parse_args(args + list(end)))

        with patch.object(cli, "Docker", side_effect=AssertionError):
            plan = parse("--queue", str(queue))
            self.assertEqual(plan["max_calls"], 10)
            self.assertEqual(plan["goals"], 3)
            self.assertEqual(plan["format"], "genesis-tools-v4")
            for other in (
                ["--goal", "x"],
                ["--queue", str(queue), "--self-directed"],
                ["--queue", str(queue), "--input", "[]"],
            ):
                with self.assertRaises(Refused):
                    parse(*other)
        self.assertFalse(self.path.exists())

    def test_output_summary(self):
        from contextlib import redirect_stdout
        from io import StringIO

        self.study()
        text = StringIO()
        with redirect_stdout(text):
            cli.display(reports.summarize(self.path))
        self.assertIn("3 → 1 → 2 → 3 → 2", text.getvalue())
        self.assertIn("No open assignments", text.getvalue())
