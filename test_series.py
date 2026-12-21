"""Longitudinal replay binds every fresh client's inputs to its predecessor."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from genesis2 import interactive, series
from genesis2.broker import driver_id, lock
from genesis2.evidence import Reader, Writer
from genesis2.isolation import Refused
from genesis2.supervisor import expected
from test_broker import LOCK, MODEL

TASK = {"goal": "Emit your first input.", "input": [55]}
FIXED = dict(mode="fixed", steps=1, tasks=[TASK])
DIRECTED = dict(mode="directed", steps=8, tasks=[TASK])
CHOICE = dict(mode="choice", steps=4, tasks=[TASK, dict(goal="Emit zero.", input=[])])
PLAN: dict = dict(version=1, sessions=[DIRECTED, CHOICE, FIXED])
CLIENTS = [LOCK, lock("codex", "sha256:" + "c" * 64)]
ACTIONS = [
    [dict(program="(store 90 (out (in 0)))", finish=True)],
    [
        dict(task=2, program="(do (put 90 0) (/ 1 0))", finish=True),
        dict(task=1, program="(call 90)", finish=True),
        dict(task=2, program="(out 0)", finish=True),
    ],
    [dict(program="(call 90)")],
]


def header(plan=PLAN, clients=CLIENTS, seed=7, model=MODEL, version=3, driver=None):
    return series.header(plan, clients, model, seed, version, driver or driver_id())


def synthetic(path, meta, actions):
    state = interactive._controller(meta)
    proof = dict(
        policy="local-container-1",
        image=meta["identity"]["image"],
        driver_sha256=meta["driver"],
        runtime=expected()["kernel"],
        removed=True,
    )
    with Writer(path) as out:
        out.put(meta)
        for x in actions:
            event, _ = state.accept(
                dict(raw=json.dumps(x), input=4, output=3, seconds=0.1)
            )
            out.put(event)
        out.put(interactive._finish(meta, state, proof, 1.0, len(actions) * 0.1))
        result = out.commit()
    return result, dict(
        world=0, at=None, digest=result, snapshot=state.world.snapshot()
    )


class Design(unittest.TestCase):
    def test_reservations(self):
        meta = header()
        self.assertEqual(meta["format"], "genesis-series-v1")
        configs = list(series.slots(meta))
        self.assertEqual([c["identity"] for c in configs], CLIENTS + [LOCK])
        self.assertEqual([c["config"]["seed"] for c in configs], [7, 15, 19])
        self.assertEqual(
            [c["format"] for c in configs],
            ["genesis-tools-v3", "genesis-tools-v4", "genesis-tools-v2"],
        )
        many = header(
            dict(version=1, sessions=[dict(DIRECTED, steps=10)] * 64), seed=2**31 - 640
        )
        self.assertEqual(sum(s["config"]["steps"] for s in series.slots(many)), 640)

    def test_invalid_reservations(self):
        for bad in (
            dict(PLAN, version=True),
            dict(PLAN, filename="../outside"),
            dict(PLAN, sessions=None),
            dict(PLAN, sessions=[CHOICE]),
            dict(PLAN, sessions=[DIRECTED] * 65),
            dict(
                PLAN,
                sessions=[dict(DIRECTED, tasks=[dict(TASK, goal="x" * 750)] * 4)] * 64,
            ),
        ):
            with self.subTest(bad=list(bad)), self.assertRaises(Refused):
                header(bad)
        for bad in (
            None,
            {},
            dict(CHOICE, mode="unknown"),
            dict(FIXED, steps=2),
            dict(FIXED, steps=True),
            dict(FIXED, extra=3),
            dict(CHOICE, steps=1),
            dict(CHOICE, tasks=[TASK]),
            dict(DIRECTED, tasks=[dict(TASK, input=[True])]),
            dict(FIXED, tasks=[]),
        ):
            with self.subTest(bad=bad), self.assertRaises(Refused):
                header(dict(PLAN, sessions=[DIRECTED, bad]))
        for override in (
            dict(seed=2**31 - 12),
            dict(seed=True),
            dict(clients=[]),
            dict(clients=[LOCK] * 4),
            dict(clients=[LOCK, {}]),
            dict(clients=None),
            dict(model="other"),
            dict(version=True),
            dict(driver="x"),
        ):
            with (
                self.subTest(fields=list(override)),
                self.assertRaises((Refused, ValueError)),
            ):
                header(**override)


class Chain(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / "series.jsonl"

    def fixture(self, change=None):
        meta = header()
        parent = None
        rows = [meta]
        for n, slot in enumerate(series.slots(meta), 1):
            slot = slot | dict(parent=parent)
            if change:
                change(n, slot)
            digest, parent = synthetic(
                self.root / f"{n:03}.jsonl", slot, ACTIONS[n - 1]
            )
            rows.append(dict(index=n, digest=digest))
        return rows

    def save(self, rows):
        self.path.unlink(missing_ok=True)
        with Writer(self.path) as out:
            for row in rows:
                out.put(row)
            return out.commit()

    def test_replay_multiple_hops(self):
        records = self.fixture()
        index = self.save(records)
        report = series.replay(self.root)
        self.assertEqual(report["digest"], index)
        self.assertEqual(report["max_calls"], 13)
        self.assertEqual(
            report["totals"],
            dict(
                calls=5,
                commits=4,
                tokens=35,
                fuel=sum(s["fuel"] for s in report["sessions"]),
                prior_calls=2,
                cross_session_calls=2,
                vm_attempted=2,
                vm_returned=2,
                vm_faulted=0,
                vm_unresolved=0,
                vm_inherited_faults=0,
                elapsed=3.0,
            ),
        )
        members = report["sessions"]
        self.assertEqual(
            [s["digest"] for s in members], [r["digest"] for r in records[1:]]
        )
        self.assertEqual([s["cross_session_calls"] for s in members], [0, 1, 1])
        self.assertEqual([s["declared"] for s in members], [1, 2, None])
        self.assertEqual([s["mode"] for s in members], ["directed", "choice", "fixed"])
        self.assertEqual([s["seed"] for s in members], [7, 15, 19])

    def test_rechained_index(self):
        original = self.fixture()
        for i, key, value in [
            (1, "index", True),
            (1, "digest", "d" * 64),
            (0, "model", "qwen3:8b"),
            (0, "driver", "f" * 64),
            (0, "seed", 11),
            (2, "filename", "/etc/passwd"),
            (0, "format", "unknown"),
        ]:
            rows = deepcopy(original)
            rows[i][key] = value
            self.save(rows)
            with self.subTest(key=key), self.assertRaises(Refused):
                series.replay(self.root)
        for rows in (
            original[:-1],
            original + original[-1:],
            [original[0], original[2], original[1], original[3]],
        ):
            self.save(rows)
            with self.assertRaises(Refused):
                series.replay(self.root)

    def test_rechained_member(self):
        def change(n, slot):
            if n == 2:
                slot["parent"]["snapshot"]["cells"][512] = 2
                slot["parent"]["snapshot"]["writers"][512] = "1"

        self.save(self.fixture(change))
        with self.assertRaises(Refused):
            series.replay(self.root)

    def test_symlinks_and_truncation(self):
        rows = self.fixture()
        self.save(rows)
        path = self.root / "002.jsonl"
        copy = path.rename(self.root / "copy")
        path.symlink_to(copy)
        with self.assertRaises((OSError, Refused)):
            series.replay(self.root)
        path.unlink()
        copy.rename(path)
        alias = self.root / "alias"
        alias.symlink_to(self.root)
        with self.assertRaises(Refused):
            series.replay(alias)
        with self.path.open("rb") as stream:
            reader = Reader(stream)
            for _ in rows:
                reader.take()
            end = stream.tell()
        with self.path.open("rb+") as stream:
            stream.truncate(end)
        with self.assertRaises(Refused):
            series.replay(self.root)


class Attribution(unittest.TestCase):
    def trace(self, second):
        root = Path(self.enterContext(TemporaryDirectory()))
        setup = header(
            dict(
                PLAN,
                sessions=[
                    DIRECTED,
                    dict(FIXED, tasks=[TASK] * len(second), steps=len(second)),
                ],
            )
        )
        first, last = series.slots(setup)
        digest, parent = synthetic(root / "001.jsonl", first, ACTIONS[0])
        other, _ = synthetic(
            root / "002.jsonl",
            last | dict(parent=parent),
            [dict(program=x) for x in second],
        )
        with Writer(root / "series.jsonl") as out:
            out.put(setup)
            out.put(dict(index=1, digest=digest))
            out.put(dict(index=2, digest=other))
            out.commit()
        return series.replay(root)["totals"]

    def test_mixed_authors(self):
        # Code is "(out (in 0))" at 90 with the terminator at 102.
        scenarios = [
            (["(put 90 (get 90))", "(do (call 90) (call 90))"], 2, 2),
            (["(store 90 (out (in 0)))", "(call 90)"], 1, 0),
            (["(do (put 90 (get 90)) (call 90))"], 0, 0),
            (["(do (put 102 0) (call 90))"], 0, 0),
            (["(do (call 90) (/ 1 0))"], 0, 0),
            (["(do (call 90) (put 90 0))"], 1, 1),
        ]
        for programs, prior, cross in scenarios:
            with self.subTest(programs=programs):
                stats = self.trace(programs)
                self.assertEqual(
                    (stats["prior_calls"], stats["cross_session_calls"]), (prior, cross)
                )
