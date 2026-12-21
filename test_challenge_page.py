from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json, base64, hashlib, re
from genesis2 import cli, challenge_cli
from genesis2.isolation import Refused
from test_challenge_cli import SUITE, LOG


class ChallengePage(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.page = self.folder / "operator-private.html"

    def invoke(self):
        output = StringIO()
        with (
            patch.object(cli, "Docker", side_effect=AssertionError("offline")),
            redirect_stdout(output),
        ):
            cli.main(
                [
                    "--json",
                    "challenge",
                    str(LOG),
                    str(SUITE),
                    "--tool",
                    "1:100",
                    "--tool",
                    "7:100",
                    "--html",
                    str(self.page),
                ]
            )
        return json.loads(output.getvalue())

    def test_complete(self):
        data = self.invoke()
        self.assertTrue(data.pop("html_created"))
        html = self.page.read_text()
        self.assertEqual(self.page.stat().st_mode & 0o777, 0o600)
        payload = html.split('<template id="payload">')[1].split("</template>")[0]
        self.assertEqual(json.loads(base64.b64decode(payload, validate=True)), data)
        self.assertNotIn(str(self.folder), html)
        self.assertNotIn("operator-private", html)
        self.assertNotIn("response_sha256", html)
        self.assertNotIn("(store 100", str(data))
        self.assertNotIn("innerHTML", html)
        self.assertIn("default-src 'none'", html)
        for tag in ["style", "script"]:
            body = html.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
            h = base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{h}'", html)
        self.assertIsNone(re.search(r"<(iframe|img|object|audio|video)\b", html))
        self.assertEqual(html.count("<script>"), 1)

    def test_destination(self):
        self.page.write_text("original")
        with self.assertRaises(FileExistsError):
            self.invoke()
        self.assertEqual(self.page.read_text(), "original")
        self.page.unlink()
        other = self.folder / "absent"
        self.page.symlink_to(other)
        with self.assertRaises(FileExistsError):
            self.invoke()
        self.assertFalse(other.exists())

    def test_cap(self):
        with patch.object(challenge_cli, "MAX_BYTES", 16), self.assertRaises(Refused):
            self.invoke()
        self.assertFalse(self.page.exists())
