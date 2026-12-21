"""Portable launchers should agree with the pinned clients through public fields."""

import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import runpy
import unittest
from unittest.mock import MagicMock, patch

from genesis2 import profiles, portable, codexwire, openwire


ROOT = Path(__file__).parent / "examples" / "adapters" / "http"
NAMES = {
    "responses": ("codex", codexwire.codex_command),
    "chat": ("opencode", openwire.open_command),
}


class HTTPExamples(unittest.TestCase):
    def setUp(self):
        with patch("subprocess.Popen", side_effect=AssertionError("no host clients")):
            code = runpy.run_path(str(ROOT / "client.py"), run_name="offline_qa")
        self.launch = code["main"]
        self.configure = code["configure"]
        self.reply = code["reply"]

    def test_source_checkout_is_not_a_guest(self):
        with patch("subprocess.Popen", side_effect=AssertionError("no host clients")):
            with patch("os.mkdir", side_effect=AssertionError("no host settings")):
                with self.assertRaises(ValueError):
                    self.launch()

    def test_refuse_malformed_event_shapes(self):
        for model in ("local", "gpt-5.4"):
            for record in (
                None,
                0,
                True,
                "event",
                [],
                {},
                {"type": "error"},
                {"error": "stop"},
            ):
                for n in (0, 1, 3, 4, 6, 7):
                    with self.subTest(model=model, record=record, n=n):
                        with self.assertRaises(ValueError):
                            self.reply(model, [record] * n, 2, True)

    def test_client_flags(self):
        for protocol, (native, command) in NAMES.items():
            profile = profiles.validate(
                json.loads((ROOT / (protocol + ".json")).read_bytes())
            )
            self.assertEqual(profile["protocol"], protocol)
            self.assertEqual(profile["version"], 2)
            self.assertEqual(profile["argv"], ["/opt/client"])
            builtin = profiles.builtin(native)
            for steps in (0, 1, 4, 10):
                with self.subTest(protocol=protocol, steps=steps):
                    port = 54218
                    if steps:
                        _, env = portable.command_for(profile, port, steps)
                        original, wanted = command(builtin, port, steps)
                    else:
                        _, env = profiles.launch(profile, port)
                        original, wanted = profiles.launch(builtin, port)
                    cmd, updates = self.configure(
                        env | {"PRIVATE_CANARY": "do-not-pass"}
                    )
                    self.assertEqual(cmd, ["/opt/harness", *original[1:]])
                    self.assertEqual(updates, wanted)
                    self.assertNotIn("do-not-pass", str(cmd) + str(updates))

    def test_control_parameters(self):
        for protocol in NAMES:
            profile = json.loads((ROOT / (protocol + ".json")).read_bytes())
            _, env = portable.command_for(profile, 31617, 2)
            for field, replacements in {
                "GENESIS_BASE_URL": [
                    "",
                    "http://127.0.0.1:0/v1",
                    "http://localhost:31617/v1",
                    "https://127.0.0.1:31617/v1",
                    "http://127.0.0.1:65536/v1",
                    "http://127.0.0.1:31617/v1\n",
                ],
                "GENESIS_MODEL": ["", "custom", "--flag"],
                "GENESIS_STEPS": ["", "1", "3", "-1", "11", "02"],
                "GENESIS_MCP_COMMAND": [
                    "{}",
                    "null",
                    "[]",
                    "junk",
                    '["extra"]',
                    env["GENESIS_MCP_COMMAND"].replace("31617", "31618"),
                    env["GENESIS_MCP_COMMAND"].replace("genesis.py", "other.py"),
                ],
            }.items():
                for replacement in replacements:
                    with (
                        self.subTest(protocol=protocol, field=field, value=replacement),
                        self.assertRaises(ValueError),
                    ):
                        self.configure(env | {field: replacement})

    def test_codex_transcript(self):
        start = [{"type": "thread.started"}, {"type": "turn.started"}]
        end = [
            {
                "type": "item.completed",
                "item": {"type": "agent_message", "text": "answer"},
            },
            {"type": "turn.completed"},
        ]
        begin = dict(
            type="mcp_tool_call",
            id="one",
            server="genesis",
            tool="step",
            status="in_progress",
        )
        calls = [
            {"type": "item.started", "item": begin},
            {"type": "item.completed", "item": begin | {"status": "completed"}},
        ]
        self.assertEqual(self.reply("gpt-5.4", start + end, 0, False), "answer")
        self.assertEqual(self.reply("gpt-5.4", start + calls + end, 1, False), "answer")
        self.assertEqual(self.reply("gpt-5.4", start + calls + end, 2, True), "answer")
        for rows in (
            start + end,
            start + calls + calls + end,
            start + calls + end + end,
            start + calls[1:] + end,
            start
            + [{"type": "item.started", "item": begin | {"tool": "other"}}, calls[1]]
            + end,
        ):
            with self.assertRaises(ValueError):
                self.reply("gpt-5.4", rows, 1, False)
        with self.assertRaises(ValueError):
            self.reply("gpt-5.4", start + calls + end, 2, False)

    def test_opencode_transcript(self):
        begin = {"type": "step_start"}
        calls = [
            begin,
            {
                "type": "tool_use",
                "part": {"tool": "genesis_step", "state": {"status": "completed"}},
            },
            {"type": "step_finish", "part": {"reason": "tool-calls"}},
        ]
        end = [
            begin,
            {"type": "text", "part": {"text": "answer"}},
            {"type": "step_finish", "part": {"reason": "stop"}},
        ]
        self.assertEqual(self.reply("local", end, 0, False), "answer")
        self.assertEqual(self.reply("local", calls + end, 1, False), "answer")
        self.assertEqual(self.reply("local", calls + end, 4, True), "answer")
        for rows in (
            end,
            calls + calls + end,
            calls + end + end,
            calls[1:] + end,
            [begin, {"type": "tool_use", "part": {"tool": "other"}}, calls[2]] + end,
        ):
            with self.assertRaises(ValueError):
                self.reply("local", rows, 1, False)
        with self.assertRaises(ValueError):
            self.reply("local", calls + end, 2, False)

    def simulate(self, data, *, exit_code=0, timeout=False):
        # Exercise the wrapper with a synthetic process. No directories, client or sockets.
        proc = MagicMock()
        proc.__enter__.return_value = proc
        proc.stdout.read.return_value = data
        if timeout:
            proc.stdout.read.side_effect = TimeoutError
        proc.wait.return_value = exit_code
        proc.poll.return_value = None if timeout else exit_code
        env = dict(
            HOME="/home/genesis",
            PATH="/usr/local/bin:/usr/bin:/bin",
            LANG="C.UTF-8",
            TERM="dumb",
            GENESIS_BASE_URL="http://127.0.0.1:23456/v1",
            GENESIS_MODEL="local",
            PRIVATE_SENTINEL="do-not-forward",
        )
        output = io.StringIO()
        self.last_output = output
        self.proc = proc
        with (
            patch.dict(self.launch.__globals__, {"__file__": "/opt/client"}),
            patch("sys.platform", "linux"),
            patch("os.getuid", return_value=65532, create=True),
            patch("os.environ", env),
            patch("os.mkdir", side_effect=AssertionError("no mkdir")),
            patch("sys.stdin") as stdin,
            patch("subprocess.Popen", return_value=proc) as run,
            redirect_stdout(output),
        ):
            stdin.buffer.read.return_value = b"synthetic public data"
            self.launch()
        self.assertNotIn("PRIVATE_SENTINEL", run.call_args.kwargs["env"])
        self.assertEqual(run.call_args.args[0][0], "/opt/harness")
        proc.stdin.write.assert_called_once_with(b"synthetic public data")
        return json.loads(output.getvalue())

    def test_wire_decoding(self):
        valid = (
            b'{"type":"step_start"}\n'
            b'{"type":"text","part":{"text":"ok"}}\n'
            b'{"type":"step_finish","part":{"reason":"stop"}}\n'
        )
        self.assertEqual(self.simulate(valid), {"text": "ok"})
        for extra in (
            b'"type":"surprise"',
            b'"extra":NaN',
            b'"extra":Infinity',
            b'"extra":1e999',
        ):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                self.simulate(b"{" + extra + b"," + valid[1:])
        with self.assertRaises(ValueError):
            self.simulate(valid.replace(b'"text":"ok"', b'"text":"bad","text":"ok"'))
        with self.assertRaises(ValueError):
            self.simulate(valid, exit_code=1)
        self.assertEqual(self.last_output.getvalue(), "")
        with self.assertRaises(ValueError):
            self.simulate(b"x" * 1048577)
        self.assertEqual(self.last_output.getvalue(), "")

    def test_interrupted_read(self):
        with self.assertRaises(TimeoutError):
            self.simulate(b"", timeout=True)
        self.proc.kill.assert_called_once_with()
        self.assertEqual(self.last_output.getvalue(), "")
