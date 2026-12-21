import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from genesis2 import interactive as t
from genesis2.broker import driver_id, text_id
from genesis2.evidence import Writer
from genesis2.isolation import Refused
from genesis2.supervisor import expected
from genesis2.transport import encode
from test_broker import IMAGE, LOCK, MODEL

PROGS = ["(store 100 (+ (in 0) 3))", "(do (put 100 1) (/ 1 0))", "(out (call 100))"]
GOAL = "Choose a method to emit input plus three."
CONF = dict(goal=GOAL, inputs=[6], steps=3, seed=89)


class Interactive(unittest.TestCase):
    def setUp(self):
        self.log = Path(self.enterContext(TemporaryDirectory())) / "test"
        self.session = self.enterContext(patch("genesis2.interactive.session"))
        self.client = self.session.return_value.__enter__.return_value
        self.client.proof.return_value = dict(
            policy="local-container-1",
            image=IMAGE,
            driver_sha256=driver_id(),
            runtime=expected()["kernel"],
            removed=True,
        )
        self.provider = self.enterContext(
            patch("genesis2.interactive.Provider")
        ).return_value
        self.change = {}
        self.start()

    def start(self):
        def frames():
            wire = self.client.wire
            for i, p in enumerate(PROGS, 1):
                task = wire.send.call_args_list[0].args[0]["task"]
                yield dict(kind="infer", index=i, task=text_id(task)) | self.change.get(
                    (i, 0), {}
                )
                yield dict(kind="call", index=i, program=p) | self.change.get(
                    (i, 1), {}
                )
                obs = wire.send.call_args.args[0]["value"]
                yield dict(
                    kind="returned", index=i, sha256=text_id(encode(obs).decode())
                ) | self.change.get((i, 2), {})
            yield dict(kind="done", steps=3) | self.change.get((3, 3), {})

        self.client.wire.read.side_effect = frames()
        self.provider.ask.side_effect = [
            dict(raw=json.dumps(dict(program=p)), input=13, output=11, seconds=0.0)
            for p in PROGS
        ]

    def run_case(self):
        return t.run(self.log, None, LOCK, MODEL, **CONF)

    def test_custody_before_next_tool(self):
        def change(event):
            if event["index"] == 1:
                self.log.unlink()

        with self.assertRaisesRegex(Refused, "journal changed"):
            t.run(self.log, None, LOCK, MODEL, **CONF, observe=change)
        self.assertEqual(self.provider.ask.call_count, 1)

    def test_series_custody_between_actions(self):
        from genesis2 import series
        from test_series import header, FIXED

        meta = header(
            dict(
                version=1,
                sessions=[dict(FIXED, steps=3, tasks=FIXED["tasks"] * 3), FIXED],
            ),
            [LOCK],
        )

        def change(event):
            if event["index"] == 1:
                (self.log / series.INDEX).unlink()

        with self.assertRaisesRegex(Refused, "journal changed"):
            series.run(self.log, None, meta, observe=change)
        self.assertEqual(self.provider.ask.call_count, 1)

    def test_replay(self):
        digest = self.run_case()
        self.assertEqual(self.provider.ask.call_count, 3)
        for i, call in enumerate(self.provider.ask.call_args_list):
            task, seed = call.args
            self.assertEqual(seed, 89 + i)
            self.assertIn(GOAL, task)
            self.assertIn(f"{i + 1} of 3", task)
            if i:
                self.assertIn("(+ (in 0) 3)", task)
            if i == 2:
                self.assertIn("zero", task)
        events = []
        result = t.replay(self.log, events.append)
        self.assertEqual(result.digest, digest)
        self.assertEqual(len(events), 3)
        self.assertEqual(events[-1]["receipt"]["output"], [9])
        self.assertEqual(events[-1]["receipt"]["reused"][0]["authors"], ["1"])
        self.assertIsNone(events[-1]["receipt"]["passed"])
        self.assertFalse(events[1]["receipt"]["committed"])
        self.session.assert_called_once()

    def test_reject_extra_request_data_and_bad_ack(self):
        for i, j, delta in [
            (1, 0, dict(extra=1)),
            (1, 0, dict(index=True)),
            (1, 1, dict(program="1")),
            (2, 2, dict(sha256="x")),
            (3, 3, dict(steps=4)),
        ]:
            self.change = {(i, j): delta}
            self.start()
            self.provider.ask.reset_mock()
            with self.assertRaises(Refused):
                self.run_case()
            self.assertEqual(self.provider.ask.call_count, i - (j == 0))
            with self.assertRaises(Refused):
                t.replay(self.log)
            self.log.unlink()

    def test_preflight(self):
        for change in [
            dict(seed=True),
            dict(steps=11),
            dict(steps=0),
            dict(inputs=[2**31]),
            dict(goal=""),
        ]:
            with self.assertRaises(Refused):
                t.run(self.log, None, LOCK, MODEL, **(CONF | change))
        with self.assertRaises(Refused):
            t.run(
                self.log,
                None,
                LOCK
                | dict(
                    profile=dict(
                        version=1,
                        name="other",
                        protocol="stdio",
                        argv=["/opt/client"],
                        output="text",
                    )
                ),
                MODEL,
                **CONF,
            )
        self.assertFalse(self.log.exists())
        self.session.assert_not_called()

    def test_cleanup_failure(self):
        self.client.proof.side_effect = Refused("failed")
        with self.assertRaises(Refused):
            self.run_case()
        with self.assertRaises(Refused):
            t.replay(self.log)

    def test_reject_malformed_action(self):
        for raw in ["", "null", '{"program":"one\\ntwo"}', '{"program":""}']:
            self.provider.ask.side_effect = [
                dict(raw=raw, input=9, output=8, seconds=0.0)
            ]
            self.client.wire.send.reset_mock()
            with self.assertRaises(Refused):
                self.run_case()
            self.assertEqual(self.client.wire.send.call_count, 1)
            self.log.unlink()
            self.start()

    def test_rehash(self):
        self.run_case()
        rows = [
            json.loads(line)["event"] for line in self.log.read_bytes().splitlines()
        ][:-1]
        for i, change in [
            (0, dict(format="old")),
            (1, dict(receipt={})),
            (2, dict(index=1)),
            (3, dict(program="1")),
            (4, dict(proof={})),
            (4, dict(elapsed=-1.0)),
        ]:
            self.log.unlink()
            with Writer(self.log) as out:
                for j, row in enumerate(rows):
                    out.put(row | change if i == j else row)
                out.commit()
            with self.assertRaises(Refused):
                t.replay(self.log)
