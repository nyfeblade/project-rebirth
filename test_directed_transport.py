import json
import unittest
from unittest.mock import patch
from genesis2.toolwire import ToolExchange
from genesis2.portable import stream_tools, StreamWrapper
from provider import Provider
from genesis2.isolation import Refused
from test_provider import TAGS, CHAT, NAME
from io import BytesIO
from unittest.mock import Mock
from genesis2.toolwire import ACK


class Directed(unittest.TestCase):
    def test_provider_schema(self):
        with patch(
            "provider._request", side_effect=[TAGS, TAGS, CHAT, TAGS]
        ) as request:
            Provider(NAME).ask("public", 342, mode="decision")
        body = request.call_args_list[2].args[0]
        self.assertEqual(
            body["format"],
            dict(
                type="object",
                required=["program", "finish"],
                additionalProperties=False,
                properties=dict(
                    program=dict(type="string"), finish=dict(type="boolean")
                ),
            ),
        )
        self.assertEqual(body["options"]["num_predict"], 512)

    def test_driver_shortens_only_on_broker_signal(self):
        frames = []
        source = iter(
            [
                dict(kind="observation", value=dict(ok=True)),
                dict(kind="observation", value=dict(ok=True), end=True),
            ]
        )
        ex = ToolExchange("task", 8, frames.append, lambda: next(source))
        for i in [1, 2]:
            ex.program = "1"
            ex.dispatch(dict(program="1"))
            self.assertEqual(ex.steps, 8 if i == 1 else 2)
        self.assertFalse(ex.done)
        with self.assertRaises(Refused):
            ex.approve(3)
        self.assertEqual([x["kind"] for x in frames], ["call", "call"])

    def test_stdio_early_end(self):
        frames = []
        value = dict(ok=True)
        source = iter(
            [
                dict(kind="dispatch", index=1, program="2"),
                dict(kind="observation", value=value, end=True),
            ]
        )
        ex = StreamWrapper("task", 9, frames.append, lambda: next(source))
        proc = Mock()
        proc.wait.return_value = 0
        data = [
            dict(type="infer", text="task"),
            dict(type="step", index=1, program="2"),
            dict(type="observed", index=1, value=value),
            dict(text=ACK),
        ]
        proc.stdout = BytesIO(
            b"".join((json.dumps(obj) + "\n").encode() for obj in data)
        )
        self.assertEqual(
            stream_tools(proc, dict(output="json"), ex), dict(kind="done", steps=1)
        )
        self.assertEqual([x["kind"] for x in frames], ["infer", "call", "returned"])
