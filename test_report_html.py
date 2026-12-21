import base64
import hashlib
from html.parser import HTMLParser
import io
import json
import re
from contextlib import redirect_stdout

from genesis2 import cli
from genesis2.schedule import open_goal
from genesis2.isolation import Refused
from test_reports import Cases


class Elements(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.policy = None

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        if tag == "meta" and dict(attrs).get("http-equiv") == "Content-Security-Policy":
            self.policy = dict(attrs)["content"]


class HtmlReport(Cases):
    def setUp(self):
        super().setUp()
        self.dst = self.base / "view.html"

    def run_report(self, *options):
        buf = io.StringIO()
        with redirect_stdout(buf):
            cli.main(
                ["--json", "report", str(self.log), str(self.dst), *map(str, options)]
            )
        return json.loads(buf.getvalue())

    def test_integrity_policy_and_data(self):
        attack = '</script><img src="https://invalid.invalid" onerror="alert(1)">'
        self.mission = open_goal(attack, [343])
        digest = self.run_fake()
        r = self.run_report("--world", 2, "--limit", 2)
        self.assertEqual(r["digest"], digest)
        self.assertEqual(r["actions"], 2)
        self.assertEqual(self.dst.stat().st_mode & 0o777, 0o600)
        doc = self.dst.read_text()
        self.assertNotIn("invalid.invalid", doc)
        self.assertNotIn(str(self.base), doc)
        parser = Elements()
        parser.feed(doc)
        self.assertNotIn("img", parser.tags)
        self.assertNotIn("iframe", parser.tags)
        self.assertEqual(parser.tags.count("script"), 1)
        assert isinstance(parser.policy, str)
        self.assertIn("default-src 'none'", parser.policy)
        self.assertNotIn("unsafe", parser.policy)
        for tag in ["script", "style"]:
            match = re.search(f"<{tag}>(.*?)</{tag}>", doc, re.S)
            assert match is not None
            source = match[1]
            key = base64.b64encode(hashlib.sha256(source.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{key}'", parser.policy)
        blob = re.search('<template id="payload">([A-Za-z0-9+/=]+)</template>', doc)
        assert blob is not None
        page = json.loads(base64.b64decode(blob[1], validate=True))
        self.assertEqual(page["events"][0]["task"]["objective"], attack)
        self.assertEqual(page["summary"]["digest"], digest)
        self.assertEqual(page["world"], 2)
        self.assertEqual(len(page["events"]), 2)
        with self.assertRaises(FileExistsError):
            self.run_report()
        self.assertEqual(doc, self.dst.read_text())

    def test_broken_source_produces_no_report(self):
        self.run_fake()
        self.log.write_bytes(self.log.read_bytes()[:-5])
        with self.assertRaises(Refused):
            self.run_report("--limit", 1)
        self.assertFalse(self.dst.exists())
