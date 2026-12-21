import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from genesis2 import team_mail, tide
from genesis2.isolation import Refused
from rebirth import viewer, wire, workspace
from rebirth.__main__ import main


class Rebirth(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = self.root / "config"
        self.run_cli("init", self.config)

    def run_cli(self, *args):
        with (
            patch.object(sys, "argv", ["rebirth", *map(str, args)]),
            redirect_stdout(io.StringIO()),
        ):
            main()

    def test_offline_first_run_and_resume(self):
        root = self.root / "mine"
        opts = ("loom", root, "--agents", self.config / "solo.json", "--steps")
        self.run_cli("run", *opts, 1)
        first = viewer.read(root, "status.json")
        self.assertEqual(first["done"], 1)
        with self.assertRaises(FileExistsError):
            self.run_cli("run", *opts, 1)
        self.run_cli("stop", root)
        self.run_cli("resume", *opts, 2)
        self.assertEqual(viewer.read(root, "status.json")["total"], 2)
        self.assertFalse((root / "STOP").exists())
        self.run_cli("audit", root)
        self.assertEqual(viewer.read(root, "Audit.json")["summary"]["retained"], 1)
        cfg = viewer.read(root, "manifest.json")
        self.assertEqual(workspace.state(root, cfg)["count"], 2)
        self.assertEqual(list(workspace.discover(self.root)), [(root, cfg)])
        html = (root / "Replay.html").read_text()
        self.assertIn("North", html)
        self.assertNotIn("GPT-6.3-Astra", html)
        self.assertNotIn(cfg["seed"], html)
        self.assertNotIn(str(self.config), html)
        with (self.config / "solo.json").open("a") as f:
            f.write("\n")
        with self.assertRaises(Refused):
            self.run_cli("resume", *opts, 3)

    def test_replay_preserves_agent_text(self):
        sample = "Codex · GPT-6.3-Astra </script> 104 inherited snapshots"
        for kind in ("loom", "raw-c", "quarry", "team"):
            cfg = {"experiment": kind, "participants": ["North", "South"]}
            page = viewer.document(cfg, [{"program": sample}]).decode()
            saved, _ = json.JSONDecoder().raw_decode(page.split("saved=", 1)[1])
            self.assertEqual(saved[0]["program"], sample)
            self.assertNotIn(sample, page)

    def test_quarry(self):
        root = self.root / "q"
        self.run_cli(
            "run", "quarry", root, "--agents", self.config / "solo.json", "--steps", 1
        )
        self.assertEqual(viewer.read(root, "status.json")["total"], 1)
        self.assertIn("North", (root / "Replay.html").read_text())

    def test_wire(self):
        packet = {
            "protocol": "rebirth/1",
            "id": "abc",
            "input_tokens": 1,
            "output_tokens": 3,
            "text": "// PASS",
        }
        raw = json.dumps(packet).encode() + b"\n"
        self.assertEqual(wire.parse(raw, packet)["output"], 3)
        for args in (
            {"id": "wrong"},
            {"protocol": "wrong"},
            {"input_tokens": False},
            {"output_tokens": -1},
            {"who": "North"},
            {"text": "\x00"},
        ):
            with self.assertRaises(Refused):
                wire.parse(json.dumps({**packet, **args}).encode() + b"\n", packet)
        for bad in (
            raw[:-1],
            raw * 2,
            b"{}\n",
            b'{"id":"a","id":"b"}\n',
            b"\xff\n",
            b"x" * wire.CAP + b"\n",
        ):
            with self.assertRaises(Refused):
                wire.parse(bad, packet)

    def test_adapter_limits(self):
        for snippet, exception in [
            ("import time;time.sleep(5)", TimeoutError),
            ("print('x'*300000)", Refused),
            ("raise SystemExit(2)", Refused),
        ]:
            with self.assertRaises(exception):
                wire.invoke(
                    [sys.executable, "-I", "-c", snippet], {}, {"id": "abc"}, 0.6
                )

    def test_pair(self):
        clients = wire.load(self.config / "pair.json", "tideglass")
        s = {
            "round": 1,
            "inherited": [],
            "rows": [],
            "participants": list(clients),
            "pilot": False,
            "stage": 0,
            "files": {},
        }
        team_mail.restore(s)
        msg = team_mail.post(s, "North", "Hello", build=1)
        self.assertEqual(msg["to"], "South")
        reply = clients["South"].message("Hello", raw_c=True, timeout=5)
        team_mail.answer(s, msg, reply)
        prompt = tide.prompt("North", s)
        self.assertIn("North and South", prompt)
        self.assertIn("Received the public message", prompt)
        for name in ("Astra", "Gemini", "prior pilot", "physics engine"):
            self.assertNotIn(name, prompt)

    def test_no_implicit_env(self):
        with patch.dict(os.environ, {"TEST_SECRET": "sensitive"}):
            c = wire.load(self.config / "solo.json", "loom")["North"]
            self.assertNotIn("TEST_SECRET", c.env)
        with self.assertRaises(Refused):
            wire.load(self.config / "solo.json", "team")
