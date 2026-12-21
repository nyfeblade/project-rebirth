import base64
import hashlib
import io
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from genesis2 import provision as p
from genesis2.isolation import Refused


class ProvisionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.blob = self.root / "client.tgz"

    def archive(self, kind=tarfile.REGTYPE, filename="package/demo", repeat=False):
        with tarfile.open(self.blob, "w:gz") as out:
            for _ in range(2 if repeat else 1):
                info = tarfile.TarInfo(filename)
                info.type = kind
                info.size = 4
                info.linkname = "../../outside" if kind == tarfile.SYMTYPE else ""
                out.addfile(info, io.BytesIO(b"test"))
        digest = hashlib.sha512(self.blob.read_bytes()).digest()
        return p.Package(
            "fake",
            "1.2.3",
            "/unused.tgz",
            base64.b64encode(digest).decode(),
            "package/demo",
        )

    def test_context_exact(self):
        dest = self.root / "ctx"
        p.context(dest, self.archive(), self.blob)
        self.assertEqual(
            sorted(f.name for f in dest.iterdir()), ["Dockerfile", "client"]
        )
        self.assertEqual((dest / "client").read_bytes(), b"test")
        self.assertEqual((dest / "client").stat().st_mode & 0o777, 0o755)
        self.assertEqual(
            (dest / "Dockerfile").read_text().splitlines(),
            ["FROM " + p.BASE, "COPY client /usr/local/bin/fake"],
        )
        with self.assertRaises(FileExistsError):
            p.context(dest, self.archive(), self.blob)

    def test_member_selection(self):
        for i, kw in enumerate(
            [
                dict(kind=tarfile.SYMTYPE),
                dict(filename="package/../demo"),
                dict(repeat=True),
            ]
        ):
            with self.subTest(kw=kw), self.assertRaises(Refused):
                p.context(self.root / str(i), self.archive(**kw), self.blob)
        self.assertFalse((self.root / "outside").exists())

    def test_integrity(self):
        spec = self.archive()
        with self.blob.open("ab") as f:
            f.write(b"changed")
        with self.assertRaises(Refused):
            p.context(self.root / "ctx", spec, self.blob)
        self.assertFalse((self.root / "ctx/client").exists())

    def test_only_catalog(self):
        d = MagicMock()
        for name in ("custom", "claude:latest", "--help", "codex\n"):
            with self.assertRaises(Refused):
                p.setup(d, name)
        self.assertEqual(d.mock_calls, [])

    def test_offline(self):
        d = MagicMock()
        with patch("genesis2.provision.download") as fetch, self.assertRaises(Refused):
            p.setup(d, "claude", cache=self.root)
        fetch.assert_not_called()
        d.run.assert_not_called()

    def test_download_rejects_redirects_and_oversize(self):
        for code, chunk in [(302, b""), (400, b""), (200, b"too large")]:
            with (
                patch("genesis2.provision.HTTPSConnection") as http,
                patch("genesis2.provision.MAX_ARCHIVE", 4),
            ):
                response = http.return_value.getresponse.return_value
                response.status = code
                response.read.side_effect = [chunk, b""]
                with self.assertRaises(Refused):
                    p.fetch(p.PACKAGES["claude"], self.root / str(code))
                self.assertEqual(http.call_args.args[0], "registry.npmjs.org")
                http.return_value.close.assert_called_once()

    def test_download_is_bounded(self):
        with patch("genesis2.provision.Channel") as channel:
            p.download(p.PACKAGES["codex"], self.root / "file")
            self.assertLessEqual(channel.call_args.kwargs["timeout"], 300)
            self.assertEqual(channel.call_args.kwargs["env"], {})
            self.assertIn("-I", channel.call_args.args[0])
            channel.return_value.__enter__.return_value.collect.assert_called_once()

    def test_check_daemon_before_setup(self):
        d = MagicMock()
        d.preflight.side_effect = Refused("no engine")
        with patch("genesis2.provision.download") as fetch, self.assertRaises(Refused):
            p.setup(d, "claude")
        fetch.assert_not_called()
