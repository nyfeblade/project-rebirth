"""Native declarations need exact JSON types on every protocol."""

from copy import deepcopy
from unittest import TestCase

from genesis2.isolation import Refused
from genesis2.portable import adapter
import test_codex_tools as codex
import test_open_tools as opened
import test_toolwire as messages


def tools():
    yield "messages", messages.PATH, messages.messages(), ("input_schema",)
    yield "responses", "/v1/responses", codex.INITIAL, ("tools", 0, "parameters")
    yield "chat", opened.PATH, opened.REQUEST, ("function", "parameters")


def parameters(body, path):
    obj = body["tools"][0]
    for part in path:
        obj = obj[part]
    return obj


class ToolSchema(TestCase):
    def test_number_boolean_confusion(self):
        for protocol, endpoint, initial, path in tools():
            for key, value in [
                ("additionalProperties", 0),
                ("additionalProperties", 0.0),
                ("minLength", True),
                ("maxLength", 4096.0),
            ]:
                body = deepcopy(initial)
                obj = parameters(body, path)
                if key != "additionalProperties":
                    obj = obj["properties"]["program"]
                    if key not in obj:
                        continue
                obj[key] = value
                with self.subTest(protocol=protocol, key=key, value=value):
                    sent = []
                    wire = adapter(protocol)(
                        messages.TASK, 1, sent.append, lambda: messages.ORDER
                    )
                    with self.assertRaises(Refused):
                        wire.post(endpoint, body)
                    self.assertEqual(sent, [])

    def test_order_independent(self):
        for protocol, endpoint, initial, path in tools():
            with self.subTest(protocol=protocol):
                body = deepcopy(initial)
                obj = parameters(body, path)
                pairs = list(obj.items())
                obj.clear()
                obj.update(reversed(pairs))
                sent = []
                wire = adapter(protocol)(
                    messages.TASK, 1, sent.append, lambda: messages.ORDER
                )
                wire.post(endpoint, body)
                self.assertEqual([msg["kind"] for msg in sent], ["infer"])
