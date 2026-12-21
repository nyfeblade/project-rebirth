"""No demonstrated programs or addresses across any tool decision mode."""

from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from genesis2 import cli, interactive, reports, schedule, series, stream_bare
from genesis2.broker import driver_id
from genesis2.evidence import Writer
from genesis2.isolation import Refused
from genesis2.world import World
from test_broker import LOCK, MODEL
from test_series import ACTIONS, PLAN, header, synthetic
from test_agenda import CONFIG, QUEUE, choice

BANNED = (
    "(in 3)",
    "(+ 4 6)",
    "(set x0 3)",
    "(get 70)",
    "(put 70",
    "(store 100",
    "(call 100)",
    "(out 19)",
    "For a different",
    "example",
    "active code address",
    "strategy",
    "Git",
    "file",
    "planning",
    "earlier journal",
)


class BareNative(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.lock = self.root / "lock"
        self.plan = self.root / "plan"
        self.log = self.root / "log"
        self.lock.write_text(json.dumps(LOCK))
        self.plan.write_text(json.dumps(PLAN))

    def launch(self, *args):
        buf = StringIO()
        with (
            patch.object(cli, "Docker", side_effect=AssertionError),
            redirect_stdout(buf),
        ):
            cli.main(["--json", *map(str, args), "--reference", "bare", "--dry-run"])
        self.assertFalse(self.log.exists())
        return json.loads(buf.getvalue())

    def test_cli(self):
        tools = self.launch(
            "tools", self.lock, self.log, "--goal", "Solve.", "--steps", 4
        )
        self.assertEqual((tools["max_calls"], tools["prompt_version"]), (4, 4))
        plan = self.launch("series", self.plan, self.log, self.lock)
        self.assertEqual((plan["max_calls"], plan["prompt_version"]), (13, 4))

    def test_human_reference_label(self):
        for cmd in [
            ["tools", self.lock, self.log, "--goal", "Work."],
            ["series", self.plan, self.log, self.lock],
        ]:
            with self.subTest(cmd=cmd[0]), redirect_stdout(StringIO()) as buf:
                cli.main([*map(str, cmd), "--reference", "bare", "--dry-run"])
                self.assertIn("Bare reference", buf.getvalue())
        path = self.log
        slot = next(series.slots(header(version=4)))
        synthetic(path, slot, ACTIONS[0])
        with redirect_stdout(StringIO()) as buf:
            cli.main(["verify", str(path)])
        self.assertIn("Bare reference", buf.getvalue())

    def test_do_not_alias_other_references(self):
        for cmd in (["run", self.lock], ["resume", self.lock, self.plan]):
            with self.assertRaisesRegex(Refused, "reference"):
                self.launch(*cmd, self.log, "--goal", "Solve.")
        with self.assertRaises(Refused):
            schedule.check_version(4)
        for version in [0, True, 4.0, 5, None]:
            with self.subTest(version=version), self.assertRaises(Refused):
                header(version=version)

    def test_no_examples_and_no_menu(self):
        grammar = stream_bare.REFERENCE.split("one prefix expression", 1)[1]
        for slot in series.slots(header(version=4)):
            state = interactive._controller(slot)
            text = state.task()
            self.assertIn(grammar, text)
            self.assertIn("Emit your first input.", text)
            self.assertEqual(
                "finish" in text,
                any(k in slot["config"] for k in ("choose_order", "self_direction")),
            )
            if "choose_order" in slot["config"]:
                self.assertIn("Emit zero.", text)
            for word in BANNED:
                self.assertNotIn(word.lower(), text.lower())

    def test_maximum_public_inputs(self):
        dense = World((-2147483648,) * 4096, ("1",) * 4096)
        program = (
            "(while (< x0 256) (do (set x0 (+ 1 x0)) (out -2147483648)))" + " " * 340
        )
        queue = deepcopy(QUEUE)
        board = CONFIG | dict(queue=queue)
        for job in queue["tasks"]:
            job["goal"] = "g" * 548
        for cfg in [
            dict(goal="x" * 768, inputs=[-2147483648] * 32, steps=3, seed=1),
            dict(
                queue=dict(
                    version=1, tasks=[dict(goal="x" * 768, input=[-2147483648] * 32)]
                ),
                self_direction=True,
                steps=3,
                seed=1,
            ),
            board,
        ]:
            ordered = "choose_order" in cfg
            meta = interactive.header(LOCK, MODEL, cfg, driver_id(), 4)
            state = interactive._controller(meta)
            state.world = dense
            for code in ["(" * 4096, program, "0"]:
                text = state.task()
                self.assertLessEqual(len(text.encode()), 7168)
                self.assertNotIn("For a different", text)
                item = choice(1, code, False)
                if not ordered:
                    fields: dict[str, str | bool] = dict(program=code)
                    if "self_direction" in cfg:
                        fields["finish"] = False
                    item["raw"] = json.dumps(fields)
                event, _ = state.accept(item)
                if code == program:
                    self.assertEqual(len(event["receipt"]["output"]), 256)

    def test_chain_and_relabel(self):
        meta = header(version=4)
        parent = None
        with Writer(self.root / series.INDEX) as index:
            index.put(meta)
            for n, slot in enumerate(series.slots(meta), 1):
                path = series.location(self.root, n)
                digest, parent = synthetic(
                    path, slot | dict(parent=parent), ACTIONS[n - 1]
                )
                index.put(dict(index=n, digest=digest))
                self.assertEqual(reports.summarize(path)["prompt_version"], 4)
            index.commit()
        result = series.replay(self.root)
        self.assertEqual(result["prompt_version"], 4)
        self.assertEqual(result["totals"]["cross_session_calls"], 2)
        first = series.location(self.root, 1)
        frames = [json.loads(line)["event"] for line in first.read_bytes().splitlines()]
        frames[0]["prompt_version"] = 3
        with Writer(self.log) as out:
            for record in frames[:-1]:
                out.put(record)
            out.commit()
        with self.assertRaises(Refused):
            interactive.replay(self.log)
