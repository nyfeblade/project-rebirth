import copy
import hashlib
import unittest
from unittest.mock import MagicMock, patch

from genesis2 import broker as b
from genesis2.isolation import Refused
from genesis2.profiles import builtin
from genesis2.supervisor import expected
from provider import DIGESTS, Provider
from test_provider import TAGS, CHAT

IMAGE = "sha256:" + "a" * 64
MODEL = "qwen3:4b"
LOCK = {"format": "genesis-client-v1", "profile": builtin("claude"), "image": IMAGE}
TASK = "Test\nReturn only JSON"
RAW = '{"program":"(out 1)"}'
ANSWER = dict(raw=RAW, input=4, output=5, seconds=0.0)
REQUEST = dict(
    kind="inference",
    task_sha256=hashlib.sha256(TASK.encode()).hexdigest(),
    client_tools=7,
)
RESULT = dict(kind="result", text=RAW)


class Broker(unittest.TestCase):
    def setUp(self):
        self.session = self.enterContext(patch("genesis2.broker.session"))
        self.client = self.session.return_value.__enter__.return_value
        self.wire = self.client.wire
        self.wire.read.side_effect = [REQUEST, RESULT]
        self.client.proof.return_value = dict(
            policy="local-container-1",
            image=IMAGE,
            driver_sha256=b.driver_id(),
            runtime=expected()["kernel"],
            removed=True,
        )
        self.provider = self.enterContext(
            patch("genesis2.broker.Provider")
        ).return_value
        self.provider.digest = DIGESTS[MODEL]
        self.provider.ask.return_value = ANSWER.copy()
        self.docker = MagicMock()

    def make(self):
        return b.Broker(self.docker, LOCK, MODEL, budget=1)

    def test_policy(self):
        client = self.make()
        got = client.ask(TASK, 4)
        self.assertEqual(client.requests, 1)
        self.assertEqual(got["raw"], RAW)
        self.assertEqual(got["client_tools"], 7)
        self.assertEqual(got["model_tools"], 0)
        self.provider.ask.assert_called_once_with(TASK, 4, mode="machine")
        self.assertEqual(
            self.wire.send.call_args_list[0].args[0],
            dict(op="run", profile=LOCK["profile"], task=TASK),
        )
        self.assertEqual(
            self.wire.send.call_args_list[1].args[0],
            dict(kind="completion", raw=RAW, input=4, output=5),
        )
        with self.assertRaises(Refused):
            client.ask(TASK, 5)
        self.assertEqual(self.session.call_count, 1)
        b.validate_answer(got, TASK, 4, LOCK, MODEL, "machine", b.driver_id())

    def test_invalid_inference(self):
        for change in [
            dict(kind="other"),
            dict(task_sha256="different"),
            dict(headers={"X": "injected"}),
            dict(client_tools=True),
            dict(client_tools=300),
            dict(model="other"),
        ]:
            self.wire.read.side_effect = [REQUEST | change, RESULT]
            with self.subTest(change=change), self.assertRaises(Refused):
                self.make().ask(TASK, 4)
        self.provider.ask.assert_not_called()

    def test_exact_reply(self):
        for event in [
            REQUEST,
            dict(kind="result", text="changed"),
            RESULT | dict(debug="unexpected"),
        ]:
            self.wire.read.side_effect = [REQUEST, event]
            client = self.make()
            with self.assertRaises(Refused):
                client.ask(TASK, 4)
            self.assertEqual(client.requests, 1)
            self.assertEqual(client.last_usage["output"], 5)

    def test_no_fallback(self):
        self.provider.ask.side_effect = OSError("offline")
        client = self.make()
        with self.assertRaises(OSError):
            client.ask(TASK, 4)
        self.assertEqual(client.requests, 1)
        self.assertEqual(self.wire.send.call_count, 1)

    def test_synthetic(self):
        self.wire.read.side_effect = [
            REQUEST | dict(task_sha256=b.text_id(b.TEST_TASK)),
            RESULT | dict(text=b.TEST_REPLY),
        ]
        got = b.qualify(self.docker, LOCK)
        self.assertEqual(got["kind"], "fixture")
        self.provider.ask.assert_not_called()

    def test_verify_mutation(self):
        got = self.make().ask(TASK, 4)
        for field in [
            "input",
            "output",
            "seconds",
            "model_tools",
            "client_tools",
            "proof",
            "seed",
            "mode",
            "digest",
            "task_sha256",
            "raw",
        ]:
            bad = copy.deepcopy(got)
            bad[field] = None
            with self.subTest(field=field), self.assertRaises(Refused):
                b.validate_answer(bad, TASK, 4, LOCK, MODEL, "machine", b.driver_id())
        with self.assertRaises(Refused):
            b.validate_answer(got, TASK + "x", 4, LOCK, MODEL, "machine", b.driver_id())

    def test_lock(self):
        self.assertEqual(b.lock("claude", IMAGE), LOCK)
        for bad in [
            dict(profile="claude"),
            dict(image="latest"),
            dict(credential="no"),
            dict(format=0),
        ]:
            with self.assertRaises(Refused):
                b.validate_lock(LOCK | bad)

    def test_strategy_contract(self):
        raw = '{"strategy":"batch"}'
        self.provider.ask.return_value = ANSWER | dict(raw=raw)
        self.wire.read.side_effect = [REQUEST, dict(kind="result", text=raw)]
        client = b.Broker(self.docker, LOCK, MODEL, budget=1, mode="strategy")
        response = client.ask(TASK, 17)
        self.provider.ask.assert_called_once_with(TASK, 17, mode="strategy")
        self.assertEqual(response["mode"], "strategy")
        self.assertEqual(response["raw"], raw)
        self.assertEqual(response["model_tools"], 0)
        with self.assertRaises(Refused):
            b.validate_answer(response, TASK, 17, LOCK, MODEL, "machine", b.driver_id())
        with self.assertRaises(Refused):
            client.ask(TASK, 18)

    def test_machine_schema(self):
        with patch(
            "provider._request", side_effect=[TAGS, TAGS, CHAT, TAGS]
        ) as request:
            Provider(MODEL).ask(TASK, 4, mode="machine")
            payload = request.call_args_list[2].args[0]
            self.assertEqual(payload["format"]["required"], ["program"])
            self.assertEqual(payload["messages"], [{"role": "user", "content": TASK}])
            self.assertNotIn("tools", payload)
            self.assertEqual(payload["model"], MODEL)

    def test_replay_enforces_admission(self):
        answer = self.make().ask(TASK, 4)
        for text, seed in [
            ("a" * 7169, 4),
            ("é" * 3585, 4),
            ("task ", 4),
            ("a\0b", 4),
            ("x", -1),
            ("x", 2**31),
        ]:
            forged = answer | dict(task_sha256=b.text_id(text), seed=seed)
            with self.subTest(length=len(text), seed=seed), self.assertRaises(Refused):
                b.validate_answer(
                    forged, text, seed, LOCK, MODEL, "machine", b.driver_id()
                )
