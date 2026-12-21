"""Independent strategy selection is a bounded, untrusted model decision."""

from unittest import TestCase
from unittest.mock import patch
from genesis2 import broker, strategies, stream, stream_core
from genesis2.isolation import Refused
from test_broker import LOCK, MODEL, TASK, Provider, TAGS, CHAT
from test_stream_core import PLAN


class Strategy(TestCase):
    def test_choices(self):
        for strategy in ("once", "batch"):
            self.assertEqual(
                strategies.select('{"strategy":"' + strategy + '"}'), strategy
            )
        for body in (
            "null",
            "{}",
            "false",
            '{"strategy":false}',
            '{"strategy":"bad"}',
            '{"strategy":"once","strategy":"batch"}',
            '{"strategy":"once","x":"bad"}',
            '[{"strategy":"once"}]',
            "\ud800",
            '{"strategy":"Once"}',
            '{"strategy":"batch"}' * 7000,
        ):
            self.assertEqual(strategies.select(body), "invalid")

    def test_public(self):
        task = next(stream_core.requests(PLAN))
        one = strategies.question(task, "once-first")
        batch = strategies.question(task, "batch-first")
        self.assertLess(one.index("once ="), one.index("batch ="))
        self.assertLess(batch.index("batch ="), batch.index("once ="))
        self.assertEqual(sorted(one.splitlines()), sorted(batch.splitlines()))
        self.assertIn(task["goal"], one)
        self.assertIn("one extra model decision", one)
        self.assertEqual(
            strategies.question(task | dict(hidden="secret"), "once-first"), one
        )
        for value in ("once", True, None, "", ["once-first"]):
            with self.assertRaises(Refused):
                strategies.question(task, value)

    def test_cue(self):
        task = next(stream_core.requests(PLAN))
        orig = task.copy()
        for choice, term in [("once", "directly"), ("batch", "Install")]:
            selected = strategies.advise(task, choice)
            self.assertIn(term, selected["goal"])
            self.assertTrue(selected["goal"].endswith(orig["goal"]))
            text = stream.prompt(selected, stream_core.State(), "", False)
            self.assertIn(stream.AUTO, text)
            self.assertIn(stream.DIRECT, text)
        self.assertEqual(strategies.advise(task, "invalid"), orig)
        with self.assertRaises(Refused):
            strategies.advise(task, "malicious")
        self.assertEqual(task, orig)

    def test_schema(self):
        with patch(
            "provider._request", side_effect=[TAGS, TAGS, CHAT, TAGS]
        ) as request:
            Provider(MODEL).ask(TASK, 4, mode="strategy")
            data = request.call_args_list[2].args[0]
        self.assertEqual(
            data["format"],
            dict(
                type="object",
                required=["strategy"],
                additionalProperties=False,
                properties=dict(strategy=dict(type="string", enum=["once", "batch"])),
            ),
        )
        self.assertNotIn("tools", data)
        self.assertEqual(data["messages"], [dict(role="user", content=TASK)])
        with patch("genesis2.broker.Provider"):
            self.assertEqual(
                broker.Broker(None, LOCK, MODEL, budget=1, mode="strategy").mode,
                "strategy",
            )

    def test_max_task(self):
        task = dict(remaining=256, goal="x" * 768, input=[-(2**31)] * 32)
        question = strategies.question(task, "batch-first")
        self.assertIn(task["goal"], question)
        self.assertIn("256", question)
        s = stream_core.State()
        for key in ("once", "batch", "invalid"):
            prompt = stream.prompt(strategies.advise(task, key), s, "x" * 160, False)
            broker.validate_task(prompt)
            self.assertIn(task["goal"], prompt)
