"""Verify what a separately launched MCP client can see at initialization."""

import json
import subprocess
import sys
from unittest import TestCase

from genesis2 import bare_reference, mcp
from genesis2.schedule import REFERENCE
from test_mcp import call, handshake, message, transcript


class Reference(TestCase):
    def invoke(self, *args, version=mcp.VERSIONS[0]):
        messages = handshake(version) + [
            message("tools/list", 2),
            call("(out (get 81))", 3),
            call("(put 81 (in 0))", 4),
            call("(do (put 81 0) (/ 1 0))", 5),
            call("(out (get 81))", 6),
            call("(out 0)", 7),
        ]
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "genesis2",
                "mcp",
                "--input",
                "[-16]",
                "--steps",
                "4",
                *args,
            ],
            input=transcript(messages),
            capture_output=True,
            timeout=10,
        )

    def test_original_unchanged(self):
        original = self.invoke()
        self.assertEqual(original.returncode, 0)
        raw = self.invoke("--reference", "original")
        self.assertEqual(raw.returncode, 0, raw.stderr)
        self.assertEqual(raw.stdout, original.stdout)
        instructions = json.loads(raw.stdout.splitlines()[0])["result"]["instructions"]
        self.assertTrue(instructions.endswith(REFERENCE[REFERENCE.index("(out n)") :]))
        self.assertIn("(store 100", instructions)

    def test_native_grammar_without_examples(self):
        for version in mcp.VERSIONS:
            with self.subTest(version=version):
                raw = self.invoke("--reference=bare", version=version)
                self.assertEqual(raw.returncode, 0, raw.stderr)
                self.assertFalse(raw.stderr)
                frames = [json.loads(line) for line in raw.stdout.splitlines()]
                self.assertEqual(len(frames), 7)
                hello = frames[0]["result"]
                self.assertEqual(hello["protocolVersion"], version)
                text = hello["instructions"]
                self.assertIn(bare_reference.EXPRESSION, text)
                self.assertIn("[-16]", text)
                self.assertIn("4 steps", text)
                for word in [
                    "(put 70",
                    "(store 100",
                    "(call 100)",
                    "JSON object",
                    "For example",
                ]:
                    self.assertNotIn(word, text)
                self.assertEqual(frames[1]["result"]["tools"], [mcp.tool()])
                values = [
                    json.loads(f["result"]["content"][0]["text"]) for f in frames[2:-1]
                ]
                self.assertEqual([v["output"] for v in values], [[0], [], [], [-16]])
                self.assertEqual([v["ok"] for v in values], [True, True, False, True])
                self.assertIn("error", frames[-1])

    def test_invalid_before_protocol(self):
        for flags in (
            ["--reference", "diagnostic"],
            ["--reference=bare", "--reference=original"],
        ):
            raw = self.invoke(*flags)
            self.assertEqual(raw.returncode, 2)
            self.assertFalse(raw.stdout)
