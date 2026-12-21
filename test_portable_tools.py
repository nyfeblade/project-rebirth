from io import BytesIO
import json
import unittest
from unittest.mock import Mock

from genesis2 import portable, profiles
from genesis2.interactive import header
from genesis2.isolation import Refused
from genesis2.toolwire import ACK, RELAY
from test_broker import LOCK, MODEL
from test_toolwire import TASK, PROGRAM, ORDER, VALUE, PATH, messages, more

PROFILE = dict(
    version=2,
    name="myclient",
    protocol="stdio",
    output="json",
    argv=["/opt/adapter"],
    tool_loop="step",
)
FIRST = dict(type="infer", text=TASK)
CALL = dict(type="step", index=1, program=PROGRAM)
NEXT = dict(type="observed", index=1, value=VALUE)
ACKED = dict(text=ACK)


def lines(*seq):
    return b"".join(json.dumps(x).encode() + b"\n" for x in seq)


class Portable(unittest.TestCase):
    def test_profiles(self):
        for name in ("messages", "responses", "chat", "stdio"):
            p = PROFILE | dict(
                protocol=name, tool_loop="step" if name == "stdio" else "mcp"
            )
            self.assertEqual(profiles.validate(p), p)
            h = header(
                LOCK | dict(profile=p),
                MODEL,
                dict(steps=2, seed=1, inputs=[], goal="test"),
                "a" * 64,
            )
            self.assertTrue(h["dispatch"].startswith("portable-"))
            if name != "stdio":
                cmd, env = portable.command_for(p, 1234, 3)
                self.assertEqual(cmd, p["argv"])
                self.assertEqual(
                    json.loads(env["GENESIS_MCP_COMMAND"]),
                    ["/usr/local/bin/python3", "-I", RELAY, "1234", "3"],
                )
                self.assertIn("127.0.0.1:1234", env["GENESIS_BASE_URL"])
                self.assertNotIn("GENESIS_MCP_COMMAND", profiles.launch(p, 1234)[1])
        for change in [
            dict(name="codex"),
            dict(version=1),
            dict(argv=["/bin/x", "--host", "x"]),
            dict(tool_loop="mcp"),
            dict(version=False),
            dict(version=2.0),
            dict(auth="credential"),
            dict(tool_loop="arbitrary"),
        ]:
            with self.assertRaises(Refused):
                profiles.validate(PROFILE | change)

    def fresh(self, api="stdio"):
        replies = iter([ORDER, dict(kind="observation", value=VALUE)])
        self.sent = []
        return portable.adapter(api)(TASK, 1, self.sent.append, lambda: next(replies))

    def stdio(self, data, code=0):
        p = Mock()
        p.stdout = BytesIO(data)
        p.stdin = BytesIO()
        p.stdin.close = lambda: None
        p.wait.return_value = code
        result = portable.stream_tools(p, PROFILE, self.fresh())
        self.commands = list(map(json.loads, p.stdin.getvalue().splitlines()))
        return result

    def test_stream(self):
        self.assertEqual(
            self.stdio(lines(FIRST, CALL, NEXT, ACKED)), dict(kind="done", steps=1)
        )
        self.assertEqual([m["kind"] for m in self.sent], ["infer", "call", "returned"])
        self.assertEqual(self.commands[0], dict(type="session", steps=1, text=TASK))
        self.assertEqual(
            self.commands[1], dict(type="action", index=1, program=PROGRAM)
        )
        self.assertEqual(self.commands[2], dict(type="result", index=1, value=VALUE))
        self.assertEqual(self.commands[3], dict(type="completion", text=ACK))

    def test_bad_stream(self):
        for raw in [
            lines(FIRST | dict(text="other"), CALL),
            lines(FIRST, CALL | dict(index=True)),
            lines(FIRST, CALL | dict(program="0")),
            lines(FIRST, CALL, NEXT | dict(value={"ok": 1, "output": [3]}), ACKED),
            lines(FIRST, CALL, NEXT, ACKED, ACKED),
            lines(FIRST, FIRST),
            lines(FIRST, CALL, NEXT, dict(text="other")),
            b" " * 70000,
        ]:
            with self.assertRaises(Refused):
                self.stdio(raw)
        with self.assertRaises(Refused):
            self.stdio(lines(FIRST, CALL, NEXT, ACKED), code=1)

    def test_history_required(self):
        ex = self.fresh("messages")
        ex.post(PATH, messages())
        with self.assertRaises(Refused):
            ex.result("text", ACK.encode())
        ex.post("/step", dict(program=PROGRAM))
        ex.post(PATH, more())
        self.assertEqual(ex.result("text", ACK.encode()), dict(kind="done", steps=1))
        with self.assertRaises(Refused):
            ex.result("json", lines(dict(text=ACK), dict(text=ACK)))

    def test_verified_dispatch_label(self):
        import test_interactive
        from genesis2 import interactive, reports

        script = test_interactive.Interactive()
        script.setUp()
        self.addCleanup(script.doCleanups)
        interactive.run(
            script.log,
            None,
            LOCK | dict(profile=PROFILE),
            MODEL,
            **test_interactive.CONF,
        )
        r = reports.summarize(script.log)
        self.assertEqual(r["dispatch"], "portable-stdio-step-1")
        self.assertEqual(r["client"], "myclient")

    def test_no_blank_final_records(self):
        with self.assertRaises(Refused):
            self.stdio(lines(FIRST, CALL, NEXT, ACKED) + b"\n\n")

    def test_transport_only_claim(self):
        p = PROFILE | dict(protocol="messages", tool_loop="mcp")
        h = header(
            LOCK | dict(profile=p),
            MODEL,
            dict(steps=1, seed=7, goal="Task", inputs=[]),
            "a" * 64,
        )
        self.assertEqual(h["dispatch"], "portable-messages-contract-1")
