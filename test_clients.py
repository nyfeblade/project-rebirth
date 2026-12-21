"""Offline tests. No real agent or socket is started here."""

import io
import json
import unittest
from unittest.mock import MagicMock, patch

from genesis2 import bridge as b
from genesis2.profiles import builtin
from genesis2.supervisor import driver_source


class BridgeTests(unittest.TestCase):
    def policy(self):
        self.events = []

        def receive():
            return dict(kind="completion", raw="done", input=20, output=2)

        return b.Exchange("messages", "test", self.events.append, receive)

    def test_transport_filter(self):
        exchange = self.policy()
        obj = dict(
            model="disallowed",
            messages=[{"role": "user", "content": "test"}],
            system="injected",
            tools=[{"name": "host"}],
            stream=True,
        )
        kind, body = exchange.post("/v1/messages?beta=true", obj)
        self.assertEqual(kind, "text/event-stream")
        self.assertIn(b"done", body)
        self.assertEqual(len(self.events), 1)
        self.assertEqual(set(self.events[0]), {"kind", "task_sha256", "client_tools"})
        self.assertEqual(self.events[0]["client_tools"], 1)
        self.assertNotIn("injected", repr(self.events))
        with self.assertRaises(ValueError):
            exchange.post("/v1/messages", obj)
        self.assertTrue(exchange.failed)

    def test_rejections(self):
        obj = {"messages": [{"role": "user", "content": "test"}]}
        for route, request in [
            ("https://server/v1/messages", obj),
            ("/v1/messages?forward=http", obj),
            ("/api/chat", obj),
            ("/v1/messages", obj | {"stream": 1}),
            ("/v1/messages", {"messages": [{"role": "user", "content": "wrong"}]}),
            (
                "/v1/messages",
                {"messages": [{"role": "user", "content": "test"}], "tools": {"a": 1}},
            ),
        ]:
            with self.subTest(route=route):
                exchange = self.policy()
                with self.assertRaises(ValueError):
                    exchange.post(route, request)
                self.assertTrue(exchange.failed)
                self.assertFalse(self.events)

    def test_output_agreement(self):
        for actual in [b"wrong", b"done", b"done\n"]:
            exchange = self.policy()
            with self.assertRaises(ValueError):
                exchange.result("text", actual)
            exchange = self.policy()
            exchange.post(
                "/v1/messages", {"messages": [{"role": "user", "content": "test"}]}
            )
            if actual == b"wrong":
                with self.assertRaises(ValueError):
                    exchange.result("text", actual)
            else:
                self.assertEqual(
                    exchange.result("text", actual), {"kind": "result", "text": "done"}
                )

    def test_portable(self):
        profile = {
            "version": 1,
            "name": "foo",
            "protocol": "stdio",
            "argv": ["/bin/demo"],
            "output": "json",
        }
        for request in [
            {"type": "infer", "text": "test"},
            {"type": "infer", "text": "altered"},
        ]:
            proc = MagicMock()
            proc.stdout = io.BytesIO(
                json.dumps(request).encode() + b'\n{"text":"done"}\n'
            )
            proc.stdin = MagicMock()
            proc.wait.return_value = 0
            exchange = self.policy()
            exchange.protocol = "stdio"
            if request["text"] == "test":
                self.assertEqual(
                    b.stdio(proc, profile, exchange), dict(kind="result", text="done")
                )
                self.assertEqual(len(self.events), 1)
            else:
                with self.assertRaises(ValueError):
                    b.stdio(proc, profile, exchange)
                self.assertFalse(self.events)

    def test_bootstrap(self):
        data = driver_source()
        self.assertIn("class Exchange", data)
        self.assertIn("def task_match", data)
        self.assertLess(len(data.encode()), 96 * 1024)
        self.assertEqual(data.count('if __name__ == "__main__"'), 1)

    def test_only_valid_configuration(self):
        for body in [
            dict(),
            dict(profile=builtin("claude"), task=""),
            dict(profile={}, task="bad"),
            dict(profile=builtin("codex"), task="x" * 40000),
        ]:
            with patch.object(b, "Popen") as child, self.assertRaises(ValueError):
                b.invoke(body, lambda _: None, lambda: None)
            child.assert_not_called()
