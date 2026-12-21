import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from copy import deepcopy
from genesis2 import interactive as t, experiments
from genesis2.broker import driver_id, text_id
from genesis2.evidence import Writer
from genesis2.isolation import Refused
from genesis2.supervisor import expected
from genesis2.transport import encode
from test_broker import IMAGE, LOCK, MODEL
from test_initiative import QUEUE, decision

ACTIONS = [
    ("(store 700 (out (in 0)))", False),
    ("(/ 1 0)", True),
    ("(call 700)", True),
    ("(call 700)", True),
]


class DirectedSession(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.log = self.root / "source"
        self.client = self.enterContext(
            patch.object(t, "session")
        ).return_value.__enter__.return_value
        self.client.proof.return_value = dict(
            policy="local-container-1",
            image=IMAGE,
            driver_sha256=driver_id(),
            runtime=expected()["kernel"],
            removed=True,
        )
        self.provider = self.enterContext(patch.object(t, "Provider")).return_value

    def study(self, steps=9, change=None, actions=ACTIONS, **kw):
        wire = self.client.wire
        wire.reset_mock()
        change = change or {}

        def frames():
            first = wire.send.call_args_list[0].args[0]["task"]
            for i, (p, f) in enumerate(actions, 1):
                yield dict(kind="infer", index=i, task=text_id(first)) | change.get(
                    (i, 0), {}
                )
                yield dict(kind="call", index=i, program=p) | change.get((i, 1), {})
                frame = wire.send.call_args.args[0]
                yield dict(
                    kind="returned",
                    index=i,
                    sha256=text_id(encode(frame["value"]).decode()),
                ) | change.get((i, 2), {})
                if frame.get("end") or i == steps:
                    break
            yield dict(kind="done", steps=i) | change.get((i, 3), {})

        wire.read.side_effect = frames()
        self.provider.ask.side_effect = [decision(p, f) for p, f in actions]
        options = (
            dict(queue=QUEUE, steps=steps, seed=81, self_direction=True, version=3) | kw
        )
        return t.run(self.log, None, LOCK, MODEL, **options)

    def test_early_and_fork(self):
        digest = self.study()
        self.assertEqual(self.provider.ask.call_count, 4)
        for i, c in enumerate(self.provider.ask.call_args_list):
            self.assertEqual(c.kwargs, dict(mode="decision"))
            self.assertEqual(c.args[1], 81 + i)
            self.assertEqual("Second job" in c.args[0], i == 3)
        obs = [
            x.args[0]
            for x in self.client.wire.send.call_args_list
            if x.args[0].get("kind") == "observation"
        ]
        self.assertEqual(
            [o.get("end", False) for o in obs], [False, False, False, True]
        )
        rows = []
        r = experiments.replay_world(self.log, rows.append)
        self.assertEqual(r.digest, digest)
        self.assertEqual(r.header["format"], "genesis-tools-v3")
        self.assertEqual(
            r.session_summary,
            dict(reason="declared", actions=4, declared=2, goals=2, unstarted=0),
        )
        self.assertEqual(rows[-1]["receipt"]["output"], [91])
        self.assertEqual(rows[-1]["receipt"]["reused"][0]["authors"], ["1"])
        parent = experiments.checkpoint(self.log, 0, 1)
        source = self.log
        self.log = self.root / "child"
        self.study(parent=parent, actions=ACTIONS[-2:])
        rows = []
        r = experiments.replay_world(self.log, rows.append, parent_path=source)
        self.assertTrue(r.parent_verified)
        self.assertTrue(
            rows[0]["receipt"]["reused"][0]["authors"][0].startswith(digest)
        )

    def test_depleted(self):
        self.study(steps=2)
        r = t.replay(self.log)
        self.assertEqual(
            r.session_summary,
            dict(reason="limit", actions=2, declared=0, goals=2, unstarted=1),
        )

    def test_compatibility_and_shape(self):
        self.study(queue=None, goal="First job", inputs=[], actions=[("0", True)])
        result = t.replay(self.log)
        self.assertEqual(result.session_summary["declared"], 1)
        self.log.unlink()
        for kw in [
            dict(steps=1),
            dict(queue=QUEUE, inputs=[]),
            dict(self_direction=1),
            dict(seed=-1),
        ]:
            with self.assertRaises(Refused):
                self.study(**kw)
            self.assertFalse(self.log.exists())

    def test_refuse_early_late_or_unconfirmed(self):
        for delta in [
            {(1, 0): dict(kind="done")},
            {(4, 3): dict(steps=9)},
            {(4, 3): dict(steps=True)},
            {(4, 2): dict(sha256="bad")},
            {(4, 1): dict(program="2")},
            {(4, 3): dict(kind="infer")},
        ]:
            with self.subTest(delta=delta), self.assertRaises(Refused):
                self.study(change=delta)
            with self.assertRaises(Refused):
                t.replay(self.log)
            self.log.unlink()

    def test_rechain(self):
        self.study()
        events = [json.loads(s)["event"] for s in self.log.read_text().splitlines()][
            :-1
        ]
        for i, patches in [
            (0, dict(format=t.CONTINUATION)),
            (1, dict(advanced=True)),
            (2, dict(finish=False)),
            (3, dict(turn=1)),
            (4, dict(step=0)),
            (4, dict(answer=decision("(call 700)", False))),
            (-1, dict(summary={})),
            (-1, dict(acknowledgements=0)),
        ]:
            mutated = deepcopy(events)
            mutated[i].update(patches)
            dest = self.root / "bad"
            with Writer(dest) as out:
                for event in mutated:
                    out.put(event)
                out.commit()
            with self.subTest(i=i, patches=patches), self.assertRaises(Refused):
                experiments.checkpoint(dest, 0, 1)
            dest.unlink()

    def test_cli(self):
        from genesis2 import cli
        import io
        from contextlib import redirect_stdout

        lock = self.root / "lock"
        queue = self.root / "queue"
        lock.write_text(json.dumps(LOCK))
        queue.write_text(json.dumps(QUEUE))

        def check(*args):
            out = io.StringIO()
            with (
                redirect_stdout(out),
                patch.object(cli, "Docker", side_effect=AssertionError),
            ):
                cli.main(
                    [
                        "--json",
                        "tools",
                        str(lock),
                        str(self.log),
                        "--self-directed",
                        "--dry-run",
                        *args,
                    ]
                )
            return json.loads(out.getvalue())

        qargs = ("--queue", str(queue))
        r = check(*qargs)
        self.assertEqual(r["format"], "genesis-tools-v3")
        self.assertEqual(r["max_calls"], 10)
        self.assertEqual(r["goals"], 2)
        r = check("--goal", "X", "--input", "[5]", "--steps", "2")
        self.assertEqual(r["goals"], 1)
        self.assertEqual(r["max_calls"], 2)
        for extra in [
            ("--input", "[]"),
            ("--steps", "1"),
            ("--steps", "0"),
            ("--steps", "11"),
        ]:
            with self.assertRaises(Refused):
                check(*qargs, *extra)

    def test_operator_timeline(self):
        from genesis2 import timeline, offline, report
        import io
        from contextlib import redirect_stdout

        self.study()
        view = timeline.collect(self.log)
        self.assertEqual(view["summary"]["session"]["declared"], 2)
        self.assertNotIn("queue", view["summary"]["config"])
        self.assertEqual(
            [e["task"]["objective"] for e in view["events"]],
            ["First job"] * 3 + ["Second job"],
        )
        self.assertEqual(view["events"][2]["program"], "(call 700)")
        self.assertTrue(view["events"][1]["finish"])
        self.assertFalse(view["events"][1]["advanced"])
        self.assertTrue(view["events"][2]["advanced"])
        buf = io.StringIO()
        with redirect_stdout(buf):
            offline.display(view["summary"])
        self.assertIn("2/2", buf.getvalue())
        self.assertIn("ungraded", buf.getvalue())
        dest = self.root / "report.html"
        report.write(self.log, dest)
        self.assertIn("e.advanced", dest.read_text())

    def test_assignment_totals(self):
        from genesis2 import timeline, offline
        import io
        from contextlib import redirect_stdout

        for limit, flags, tasks in [
            (9, [False, False, True, True], 2),
            (2, [False, True], 1),
            (3, [False, False, True], 1),
        ]:
            with self.subTest(limit=limit):
                self.study(steps=limit)
                view = timeline.collect(self.log)
                stats = view["summary"]
                self.assertEqual(stats["arms"]["open"]["tasks"], tasks)
                self.assertEqual(stats["arms"]["open"]["attempts"], len(flags))
                self.assertEqual([e["final"] for e in view["events"]], flags)
                inspected = offline.inspect(self.log)
                self.assertEqual(inspected["arms"], stats["arms"])
                self.assertEqual([e["final"] for e in inspected["details"]], flags)
                buf = io.StringIO()
                with redirect_stdout(buf):
                    offline.display(stats)
                self.assertIn(f"{len(flags)}/{limit} actions", buf.getvalue())
                self.assertIn(f"{limit - len(flags)} unused", buf.getvalue())
                self.log.unlink()

    def test_last_action_progress(self):
        import io
        from contextlib import redirect_stdout
        from genesis2 import operator, reports

        self.study(steps=2, actions=[("1", False)] * 2)
        buf = io.StringIO()
        with redirect_stdout(buf):
            reports.summarize(self.log, observe=operator.progress)
        first, last = buf.getvalue().splitlines()
        self.assertIn("continue", first)
        self.assertIn("action limit reached", last)
        self.assertNotIn("continue", last)
