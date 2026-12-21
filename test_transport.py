import os
from pathlib import Path
import stat
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from genesis2.transport import Channel, Docker, Refused, decode, encode


def pipe(script, **kw):
    return Channel([sys.executable, "-I", "-u", "-c", script], env={}, **kw)


class ChannelTests(unittest.TestCase):
    def test_exchange(self):
        with pipe(
            "import sys;print('{\"ready\":1}');print(sys.stdin.readline().strip())",
            timeout=2,
        ) as c:
            self.assertEqual(c.read(), dict(ready=1))
            c.send({"test": "日本語"})
            self.assertEqual(c.read(), {"test": "日本語"})
            c.finish()
        self.assertEqual(c.process.returncode, 0)

    def test_broken_json(self):
        for raw in (
            b'{"a":1,"a":2}',
            b"0",
            b'{"n":NaN}',
            b'{"n":1e9999}',
            b'"str"',
            b"{} {}",
            b'{"x":"\xff"}',
            b'{"x":' + b"[" * 1500 + b"]" * 1500 + b"}",
        ):
            with self.subTest(raw=raw[:20]), self.assertRaises(Refused):
                decode(raw)
        with self.assertRaises(Refused):
            encode(dict(a=float("inf")))

    def test_failure(self):
        for script in [
            "pass",
            'print("broken")',
            'print("{}",end="")',
            'print("x"*9000)',
            'import sys;sys.stderr.write("z"*9000)',
        ]:
            with self.subTest(script=script), pipe(script, timeout=2, limit=2048) as c:
                with self.assertRaises(Refused):
                    c.read()
            self.assertIsNotNone(c.process.poll())

    def test_quotas_and_late_output(self):
        for script in [
            'print("{}"); print("{}")',
            'print("{}");exit(2)',
            'print("{}");import sys;print("stderr",file=sys.stderr)',
        ]:
            with pipe(script, timeout=2) as c:
                c.read()
                with self.assertRaises(Refused):
                    c.finish()
        with pipe("print('{}');print('{}')", timeout=2, frames=1) as c:
            self.assertEqual(c.read(), {})
            with self.assertRaises(Refused):
                c.read()

    def test_deadline(self):
        start = time.monotonic()
        with pipe("import time; time.sleep(30)", timeout=0.2) as c:
            with self.assertRaises(Refused):
                c.read()
        self.assertLess(time.monotonic() - start, 2)
        self.assertIsNotNone(c.process.poll())

    def test_blocked_stdin(self):
        with pipe("import time; time.sleep(30)", timeout=0.2) as c:
            with self.assertRaises(Refused):
                c.send(dict(payload="x" * 800000))

    def test_no_write_after_deadline(self):
        with pipe("pass", timeout=0.01) as c:
            time.sleep(0.03)
            with self.assertRaises(Refused):
                c.send({})

    def test_one_shot(self):
        with pipe("import sys;print(sys.stdin.buffer.read().hex())", timeout=2) as c:
            self.assertEqual(c.collect(b"abc"), b"616263\n")
        with pipe(
            'import sys;print("secret",file=sys.stderr);sys.exit(3)', timeout=2
        ) as c:
            with self.assertRaises(Refused) as failure:
                c.collect()
            self.assertNotIn("secret", str(failure.exception))

    def test_bad_socket(self):
        for value in [
            "/dev/null",
            "ssh://server",
            "tcp://example:1234",
            "relative.sock",
            "/does/not/exist",
        ]:
            with self.assertRaises(Refused):
                Docker(value)

    def test_client_configuration(self):
        import socket

        with (
            tempfile.TemporaryDirectory() as temp,
            socket.socket(socket.AF_UNIX) as sock,
        ):
            name = str(Path(temp) / "docker.sock")
            sock.bind(name)
            with patch.dict(
                os.environ,
                {
                    "AUTH_TOKEN": "mustneverappear",
                    "DOCKER_HOST": "ssh://elsewhere",
                    "HTTP_PROXY": "dummy",
                },
            ):
                with (
                    patch.object(Path, "is_file", return_value=True),
                    patch("os.access", return_value=True),
                    Docker(name) as docker,
                ):
                    argv, env = docker.command("info")
                    self.assertTrue(Path(argv[0]).is_absolute())
                    self.assertIn("unix://" + name, argv)
                    directory = Path(argv[argv.index("--config") + 1])
                    self.assertEqual(list(directory.iterdir()), [])
                    self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)
                    self.assertEqual(set(env), {"HOME", "PATH", "LANG"})
                    self.assertNotIn("mustneverappear", repr((argv, env)))
            self.assertFalse(directory.exists())

    def test_engine_capabilities(self):
        expected = dict(
            Architecture="aarch64",
            OSType="linux",
            CgroupVersion="2",
            CpuCfsQuota=True,
            CpuCfsPeriod=True,
            MemoryLimit=True,
            SwapLimit=True,
            PidsLimit=True,
            DefaultRuntime="runc",
            SecurityOptions=["name=seccomp,profile=builtin", "name=cgroupns"],
        )
        from unittest.mock import MagicMock

        d = MagicMock()
        d.run.return_value = encode(expected)
        self.assertEqual(Docker.preflight(d), expected)
        for field in expected:
            d.run.return_value = encode({**expected, field: None})
            with self.subTest(field=field), self.assertRaises(Refused):
                Docker.preflight(d)
        d.run.return_value = b"[]"
        with self.assertRaises(Refused):
            Docker.preflight(d)
