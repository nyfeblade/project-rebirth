from pathlib import Path
from unittest.mock import patch, MagicMock
from tempfile import TemporaryDirectory
import io
import json
import tarfile
import unittest
import hashlib
import base64
from dataclasses import replace
from contextlib import redirect_stdout

from genesis2 import provision as p, cli
from genesis2.isolation import Refused
from genesis2.broker import validate_lock
from test_broker import IMAGE


class PiSetup(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.src = self.root / "pi.tgz"
        self.dest = self.root / "build"
        self.files = [
            "package/package.json",
            "package/dist/bundle/cli.js",
            "package/dist/bundle/cli-runtime.js",
            "package/dist/bundle/chunks/a-eT.js",
        ]

    def package(self, extras=None):
        with tarfile.open(self.src, "w:gz") as f:
            for k in (
                self.files
                + ["package/examples/other.js", "package/postinstall.sh"]
                + (extras or [])
            ):
                item = tarfile.TarInfo(k)
                item.size = 2
                if k.endswith("symlink.js"):
                    item.type = tarfile.SYMTYPE
                    item.linkname = "../../outside"
                    item.size = 0
                f.addfile(item, io.BytesIO(b"{}"))
        return replace(
            p.PACKAGES["pi"],
            integrity=base64.b64encode(
                hashlib.sha512(self.src.read_bytes()).digest()
            ).decode(),
        )

    def test_bundle(self):
        p.js_bundle(self.dest, self.package(), self.src)
        files = sorted(
            str(f.relative_to(self.dest)) for f in self.dest.rglob("*") if f.is_file()
        )
        self.assertEqual(files, sorted(name[8:] for name in self.files))

    def test_deny_unsafe_or_duplicate(self):
        for i, member in enumerate(
            [
                "package/dist/bundle/../other.js",
                "package/dist/bundle/symlink.js",
                "package/dist/bundle/chunks/a-eT.js",
                "package/dist/bundle/cli.JS",
            ]
        ):
            with self.subTest(member=member), self.assertRaises(Refused):
                p.js_bundle(self.root / str(i), self.package([member]), self.src)
        self.assertFalse((self.root / "outside").exists())

    def test_digest_then_layout(self):
        spec = self.package()
        self.src.write_bytes(b"bad")
        with self.assertRaisesRegex(Refused, "digest"):
            p.js_bundle(self.dest, spec, self.src)
        self.files.remove("package/dist/bundle/cli-runtime.js")
        with self.assertRaises(Refused):
            p.js_bundle(self.root / "truncated", self.package(), self.src)

    def test_offline_must_have_both(self):
        d = MagicMock()
        self.package()
        (self.root / p.PACKAGES["pi"].filename).write_bytes(self.src.read_bytes())
        with (
            patch.object(p, "download") as online,
            self.assertRaisesRegex(Refused, "node-linux-arm64"),
        ):
            p.setup(d, "pi", cache=self.root)
        d.run.assert_not_called()
        online.assert_not_called()

    def test_setup_registers_portable_profile(self):
        path = self.root / "pi.lock"
        with (
            patch.object(cli, "Docker"),
            patch.object(cli, "setup", return_value=IMAGE),
            patch.object(cli, "probe", return_value={}),
            patch.object(cli, "qualify", return_value={}),
            redirect_stdout(io.StringIO()),
        ):
            cli.main(["--json", "setup", "pi", str(path)])
        lock = validate_lock(json.loads(path.read_bytes()))
        self.assertEqual(
            lock["profile"],
            dict(
                version=2,
                name="pi",
                protocol="messages",
                tool_loop="mcp",
                output="text",
                argv=["/opt/client"],
            ),
        )

    def test_bundle_permissions(self):
        import os

        for mask in (0o077, 0):
            dest = self.root / str(mask)
            spec = self.package()
            previous = os.umask(mask)
            try:
                p.js_bundle(dest, spec, self.src)
            finally:
                os.umask(previous)
            for path in [dest, *dest.rglob("*")]:
                with self.subTest(path=path, mask=mask):
                    self.assertEqual(
                        path.stat().st_mode & 0o777, 0o755 if path.is_dir() else 0o644
                    )

    def test_temporary_session_preserves_full_turn_history(self):
        import runpy

        main = runpy.run_path(str(p.PI_FILES / "client.py"))["main"]
        for tools in (True, False):
            with self.subTest(tools=tools):
                env = dict(
                    HOME="/home/guest",
                    PATH="/usr/local/bin",
                    TERM="dumb",
                    LANG="C",
                    GENESIS_MODEL="synthetic",
                    GENESIS_BASE_URL="http://127.0.0.1:12345",
                    UNRELATED="private",
                )
                if tools:
                    env["GENESIS_MCP_COMMAND"] = json.dumps(
                        [
                            "/usr/local/bin/python3",
                            "-I",
                            "/tmp/genesis.py",
                            "12345",
                            "10",
                        ]
                    )
                runtime = MagicMock()
                runtime.environ = env
                folder = self.root / f"private-{tools}"

                def private(name):
                    self.assertEqual(name, "/tmp/pi-agent")
                    return folder

                with patch.dict(main.__globals__, {"os": runtime, "Path": private}):
                    main()
                self.assertEqual(
                    json.loads((folder / "settings.json").read_text()),
                    {"compaction": {"enabled": False}},
                )
                self.assertEqual(folder.stat().st_mode & 0o077, 0)
                runtime.execve.assert_called_once()
                _, command, child = runtime.execve.call_args.args
                self.assertNotIn("UNRELATED", child)
                self.assertIn("--no-session", command)
                self.assertIn("--offline", command)
                self.assertEqual(command[command.index("--agent-dir") + 1], str(folder))
                self.assertEqual((folder / "mcp.json").exists(), tools)
                if tools:
                    self.assertEqual(
                        command[command.index("--tools") + 1], "mcp__genesis__step"
                    )
                else:
                    self.assertIn("--no-tools", command)
                model = json.loads((folder / "models.json").read_text())["providers"][
                    "genesis"
                ]["models"][0]
                self.assertEqual(
                    (model["contextWindow"], model["maxTokens"]), (8192, 512)
                )
