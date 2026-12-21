"""Replay must prove when automation was possible and when a guest was necessary."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from genesis2 import broker, evidence, stream, supervisor
from genesis2.isolation import Refused
from genesis2.models import resolve
from test_broker import IMAGE, LOCK, MODEL
from test_stream_core import PLAN, SETUP, raw


class Client:
    def __init__(self, programs):
        self.programs = iter(programs)
        self.prompts = []
        self.requests = 0
        self.last_usage = None

    def ask(self, task, seed):
        self.requests += 1
        self.prompts.append((task, seed))
        response = next(self.programs)
        self.last_usage = dict(input=37, output=11, seconds=0.0)
        if isinstance(response, BaseException):
            raise response
        return dict(
            raw=response,
            **self.last_usage,
            model=MODEL,
            digest=resolve(MODEL).digest,
            mode="machine",
            seed=seed,
            elapsed=0.2,
            task_sha256=broker.text_id(task),
            proof=dict(
                policy="local-container-1",
                image=IMAGE,
                runtime=supervisor.expected()["kernel"],
                driver_sha256=broker.driver_id(),
                removed=True,
            ),
            client_tools=0,
            model_tools=0,
        )


def meta(**edits):
    return (
        stream.header(deepcopy(LOCK), MODEL, deepcopy(PLAN), manual=False, seed=13)
        | edits
    )


class Record(TestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.dir / "work"
        self.make = self.enterContext(patch.object(stream, "Broker"))
        self.client = Client([raw(SETUP), raw("(out (get 0))")])
        self.make.return_value = self.client

    def test_boundaries(self):
        src = meta()
        rows = []
        stamp = stream.run(self.path, None, src, observe=rows.append)
        self.assertEqual(self.client.requests, 2)
        self.assertEqual([seed for task, seed in self.client.prompts], [13, 16])
        self.assertNotIn("Return the previous balance", self.client.prompts[0][0])
        self.assertNotIn("[-3]", self.client.prompts[0][0])
        self.assertIn("0 values [10]", self.client.prompts[1][0])
        self.assertEqual([row["seed"] for row in rows], [13, 14, 15, 16])
        self.assertEqual(
            [r["answer"] is None for r in rows], [False, True, True, False]
        )
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        replayed = []
        commits = []
        traces = []
        result = stream.replay(
            self.path,
            replayed.append,
            on_commit=lambda *x: commits.append(x),
            on_trace=lambda *x: traces.append(x),
        )
        self.assertEqual(stamp, result.digest)
        self.assertEqual(result.header, src)
        self.assertEqual(replayed, rows)
        self.assertEqual([v[1] for v in commits], [1, 2, 3, 4])
        self.assertEqual([v[1].cells[0] for v in traces], [0, 5, 2, 10])
        self.assertEqual(result.worlds[0].cells[0], 10)
        self.make.assert_called_once()

    def test_repair_visible_only_after_failure(self):
        client = Client(
            [
                raw(
                    "(store 100 (if (< (in 0) 0) (do (put 0 9999999) (/ 1 0)) (out 1)))"
                ),
                raw(SETUP),
                raw("(out (get 0))"),
            ]
        )
        self.make.return_value = client
        stream.run(self.path, None, meta())
        self.assertEqual(client.requests, 3)
        self.assertIn("zero", client.prompts[1][0])
        self.assertNotIn("0 values [9999999]", client.prompts[1][0])
        self.assertNotIn("division by zero", client.prompts[2][0])
        self.assertEqual(stream.replay(self.path).worlds[0].cells[0], 5)

    def test_manual_and_invalid_submission(self):
        client = Client([raw(SETUP), "{}", raw("(put 3 1)"), raw("(out 1)")])
        self.make.return_value = client
        stream.run(self.path, None, meta(config=dict(manual=True, seed=13)))
        rows = []
        stream.replay(self.path, rows.append)
        self.assertEqual(client.requests, 4)
        self.assertEqual([ev["route"] for ev in rows], ["failed"] * 3 + ["direct"])
        self.assertNotIn("automatic answer", client.prompts[0][0])

    def test_mutations_cannot_influence_later_jobs_or_trace(self):
        config = meta()

        def destroy(e):
            config.clear()
            e.clear()

        stream.run(self.path, None, config, observe=destroy)
        rows = []
        stream.replay(self.path, rows.append, on_trace=lambda e, *_: destroy(e))
        self.assertEqual(rows[-1]["receipt"]["output"], [10])
        self.assertEqual(self.client.requests, 2)

    def test_failed_guest_and_live_proof(self):
        client = Client([raw(SETUP), Refused("guest aborted")])
        self.make.return_value = client
        with self.assertRaisesRegex(Refused, "guest aborted"):
            stream.run(self.path, None, meta())
        with self.assertRaises(Refused):
            stream.replay(self.path)
        failure = json.loads(self.path.read_bytes().splitlines()[-2])["event"]
        self.assertEqual(failure["attempts"], 2)
        self.assertEqual(failure["unconfirmed"], client.last_usage)
        self.path.unlink()
        broken = self.client.ask("different", 13)
        with (
            patch.object(client, "ask", return_value=broken),
            self.assertRaises(Refused),
        ):
            stream.run(self.path, None, meta())

    def test_preflight(self):
        for bad in [
            dict(config=dict(manual=1, seed=13)),
            dict(config=dict(manual=False, seed=2**31 - 3)),
            dict(driver="9" * 64),
            dict(plan=PLAN | dict(blocks=[])),
            dict(extra=3),
            dict(parent=None),
            dict(prompt_version=True),
            dict(format="v2"),
            dict(digest="8" * 64),
        ]:
            with self.subTest(bad=bad), self.assertRaises(Refused):
                stream.run(self.path, None, meta(**bad))
            self.assertFalse(self.path.exists())
        self.make.assert_not_called()

    def test_relinked_mutations(self):
        stream.run(self.path, None, meta())
        rows = [json.loads(v)["event"] for v in self.path.read_bytes().splitlines()]
        for i, edit in [
            (0, dict(prompt_version=True)),
            (1, dict(handler=101)),
            (1, dict(answer=rows[1]["answer"] | dict(proof={}))),
            (2, dict(parts=[])),
            (2, dict(answer=rows[1]["answer"])),
            (3, dict(seed=17)),
            (4, dict(route="automatic")),
            (5, dict(calls=3)),
        ]:
            other = self.dir / "other"
            with evidence.Writer(other) as writer:
                for n, row in enumerate(rows[:-1]):
                    writer.put(row | edit if i == n else row)
                writer.commit()
            with self.subTest(i=i), self.assertRaises(Refused):
                stream.replay(other)
            other.unlink()
        self.path.write_bytes(
            b"\n".join(self.path.read_bytes().splitlines()[:-1]) + b"\n"
        )
        with self.assertRaises(Refused):
            stream.replay(self.path)

    def test_extreme_public_description(self):
        from genesis2 import stream_core as core
        from genesis2.world import World

        state = core.State(World(cells=(92,) * 4096), 4011)
        task = next(
            core.requests(
                dict(
                    version=1,
                    name="dense",
                    blocks=[dict(goal='"' * 768, inputs=[[-(2**31)] * 32])],
                )
            )
        )
        text = stream.prompt(task, state, "reason" * 60, False)
        self.assertLessEqual(len(text.encode()), 7168)
        self.assertIn("partial view", text)
        self.assertIn("4011", text)
        self.assertIn(task["goal"], text)

    def test_no_new_sessions_after_lost_custody(self):
        def replace(event):
            self.path.rename(self.dir / "old")
            self.path.write_bytes(b"other")

        with self.assertRaisesRegex(Refused, "journal changed"):
            stream.run(self.path, None, meta(), observe=replace)
        self.assertEqual(self.client.requests, 1)
        self.assertEqual(self.path.read_bytes(), b"other")

    def test_no_future_content(self):
        src = meta()
        src["plan"]["blocks"][0]["inputs"][1] = [6789012]
        src["plan"]["blocks"][1]["goal"] = "HiddenUntilBlockTwo"
        src["plan"]["name"] = "privatename"
        stream.run(self.path, None, src)
        first = self.client.prompts[0][0]
        for marker in ("6789012", "HiddenUntilBlockTwo", "privatename", IMAGE):
            self.assertNotIn(marker, first)
