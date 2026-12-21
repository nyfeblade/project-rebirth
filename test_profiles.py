import json
import unittest

from genesis2 import profiles as p
from genesis2.isolation import Refused


def events(*items):
    return b"".join(json.dumps(item).encode() + b"\n" for item in items)


class ProfileTests(unittest.TestCase):
    def test_builtin(self):
        for name, api in [
            ("claude", "messages"),
            ("codex", "responses"),
            ("opencode", "chat"),
        ]:
            profile = p.builtin(name)
            self.assertEqual(profile["protocol"], api)
            cmd, env = p.launch(profile, 12345)
            self.assertEqual(cmd[0], "/usr/local/bin/" + name)
            self.assertIn("http://127.0.0.1:12345", repr((cmd, env)))
            self.assertNotIn("dangerously", repr(cmd))
            if name == "claude":
                self.assertEqual(cmd[cmd.index("--tools") + 1], "")
                self.assertIn("--strict-mcp-config", cmd)
                self.assertIn("--bare", cmd)
            if name == "codex":
                self.assertIn("--ignore-user-config", cmd)
                self.assertIn("--ephemeral", cmd)
            if name == "opencode":
                self.assertIn("--pure", cmd)

    def test_portable(self):
        custom = dict(
            version=1,
            name="myassistant",
            protocol="stdio",
            argv=["/opt/client"],
            output="text",
        )
        self.assertEqual(p.validate(custom), custom)
        self.assertEqual(p.launch(custom, 0), (["/opt/client"], {}))
        for api in ["messages", "responses", "chat"]:
            obj = custom | dict(
                protocol=api, argv=["/opt/client", "--base", "{endpoint}"]
            )
            cmd, env = p.launch(obj, 43333)
            self.assertTrue(cmd[-1].startswith("http://127.0.0.1:43333"))
            self.assertEqual(set(env), {"GENESIS_BASE_URL", "GENESIS_MODEL"})
        for bad in [
            dict(name="claude"),
            dict(version=True),
            dict(version=2),
            dict(name="!"),
            dict(api_key="not-a-real-key"),
            dict(argv=["../../x"]),
            dict(argv=["/a", "bad\0"]),
            dict(argv=["/a", "\x1b[0m"]),
            dict(argv=["/dev/../a"]),
            dict(argv=[]),
            dict(argv=["--help"]),
            dict(output="shell"),
            dict(protocol="custom"),
            dict(argv=["/a"] * 100),
            dict(name="c" * 300),
        ]:
            with self.subTest(bad=bad), self.assertRaises(Refused):
                p.validate(custom | bad)

    def test_native_outputs(self):
        claude = dict(
            type="result",
            subtype="success",
            is_error=False,
            result="ok",
            num_turns=1,
            permission_denials=[],
        )
        codex = [
            {"type": "thread.started"},
            {"type": "turn.started"},
            {"type": "item.completed", "item": {"type": "agent_message", "text": "ok"}},
            {"type": "turn.completed"},
        ]
        opencode = [
            dict(type="step_start"),
            dict(type="text", part=dict(text="ok")),
            dict(type="step_finish", part=dict(reason="stop")),
        ]
        for name, rows in [
            ("claude", [claude]),
            ("codex", codex),
            ("opencode", opencode),
        ]:
            self.assertEqual(p.answer(name, events(*rows)), "ok")
            for broken in [[], rows + rows, rows[:-1], rows + [dict(type="error")]]:
                with self.assertRaises(Refused):
                    p.answer(name, events(*broken))
        for change in [
            dict(is_error=True),
            dict(num_turns=2),
            dict(permission_denials=["Bash"]),
        ]:
            with self.assertRaises(Refused):
                p.answer("claude", events(claude | change))
        with self.assertRaises(Refused):
            p.answer(
                "codex",
                events(
                    *codex[:2],
                    {"type": "item.started", "item": {"type": "command_execution"}},
                    *codex[2:],
                ),
            )
        with self.assertRaises(Refused):
            p.answer(
                "opencode", events(*opencode[:1], {"type": "tool_use"}, *opencode[1:])
            )

    def test_tasks(self):
        for protocol, key, typ in [
            ("messages", "messages", "text"),
            ("responses", "input", "input_text"),
            ("chat", "messages", "text"),
        ]:
            data: dict = {
                key: [
                    {
                        "role": "user",
                        "content": [{"type": typ, "text": "literal question"}],
                    }
                ],
                "tools": [{"type": "shell"}],
                "stream": True,
            }
            self.assertEqual(p.task_match(protocol, data, "literal question"), 1)
            with self.assertRaises(Refused):
                p.task_match(protocol, data, "question")
            data[key][0]["role"] = "system"
            with self.assertRaises(Refused):
                p.task_match(protocol, data, "literal question")
        self.assertEqual(
            p.task_match(
                "chat", {"messages": [{"role": "user", "content": "task"}]}, "task"
            ),
            0,
        )

    def test_response_formats(self):
        for api in ["chat", "messages", "responses"]:
            for stream in [True, False]:
                mime, body = p.render(api, "literal\nanswer", stream, 17, 12)
                self.assertIn(b"literal\\nanswer", body)
                self.assertIn(b"17", body)
                if stream:
                    self.assertEqual(mime, "text/event-stream")
                    self.assertIn(b"data: ", body)
                else:
                    self.assertEqual(mime, "application/json")
                    self.assertIsInstance(json.loads(body), dict)

    def test_credentials_never_profile_arguments(self):
        for args in [
            ["--api-key", "synthetic-test"],
            ["--url", "https://user:pw@example.org"],
            ["--base", "https://example.org"],
            ["--settings", "config.json"],
        ]:
            with self.subTest(flag=args[0]), self.assertRaises(Refused):
                p.validate(
                    dict(
                        version=1,
                        name="clean",
                        protocol="chat",
                        output="text",
                        argv=["/opt/agent", *args],
                    )
                )

    def test_numbers_must_be_exact(self):
        for raw in [b'{"n":NaN}', b'{"n":Infinity}', b'{"n":1e9999}']:
            with self.subTest(raw=raw), self.assertRaises(Refused):
                p.parse_line(raw)
        for turns in (1.0, True):
            with self.subTest(turns=turns), self.assertRaises(Refused):
                p.answer(
                    "claude",
                    events(
                        dict(
                            type="result",
                            subtype="success",
                            is_error=False,
                            result="ok",
                            num_turns=turns,
                            permission_denials=[],
                        )
                    ),
                )

    def test_malformed_parts(self):
        for field in [None, [], True, "bad"]:
            for pos in [1, 2]:
                rows: list[dict] = [
                    dict(type="step_start"),
                    dict(type="text", part=dict(text="ok")),
                    dict(type="step_finish", part=dict(reason="stop")),
                ]
                rows[pos]["part"] = field
                with self.subTest(pos=pos), self.assertRaises(Refused):
                    p.answer("opencode", events(*rows))
