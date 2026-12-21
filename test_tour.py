from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import base64, json
from qa import tour
from genesis2 import transport


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.targets = set()

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.targets.add(dict(attrs)["href"])


class Tour(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.dest = self.root / "user reports"
        self.enterContext(
            patch.object(
                transport.Docker, "__init__", side_effect=AssertionError("offline")
            )
        )

    def page(self, name):
        html = (self.dest / (name + ".html")).read_text()
        return json.loads(
            base64.b64decode(
                html.split('<template id="payload">')[1].split("</template>")[0]
            )
        )

    def test_links(self):
        tour.create(self.dest)
        index = self.dest / "StartHere.html"
        html = index.read_text()
        self.assertNotIn(str(self.root), html)
        self.assertNotIn("<script", html)
        self.assertIn("default-src 'none'", html)
        self.assertNotIn("http", html.replace("http-equiv", ""))
        self.assertIn("--bare", html)
        links = Links()
        links.feed(html)
        self.assertEqual(
            links.targets, {p.name for p in self.dest.iterdir() if p != index}
        )
        self.assertEqual(len(links.targets), 11)
        self.assertEqual(self.dest.stat().st_mode & 0o777, 0o700)
        for file in self.dest.iterdir():
            self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        for name, correct, calls in [
            ("Planning", 12, 4),
            ("Service", 7, 12),
            ("Automation", 12, 2),
            ("Repair", 6, 9),
        ]:
            run = self.page(name)["score"]["runs"][0]
            self.assertEqual(run["totals"]["correct"], correct)
            self.assertEqual(run["totals"]["calls"], calls)
            self.assertIn(f"{correct}/{run['totals']['requests']}", html)
        self.assertEqual(self.page("Handoff")["summary"]["ancestry"], "verified")
        self.assertEqual(self.page("ToolTrials")["tools"][1]["vs_first"]["both"], 0)
        with self.assertRaises(FileExistsError):
            tour.create(self.dest)

    def test_destination(self):
        other = self.root / "other"
        self.dest.symlink_to(other)
        with self.assertRaises(FileExistsError):
            tour.create(self.dest)
        self.assertFalse(other.exists())

    def test_failure_leaves_no_index(self):
        with patch.object(tour.report, "write", side_effect=ValueError("failed")):
            with self.assertRaises(ValueError):
                tour.create(self.dest)
        self.assertFalse((self.dest / "StartHere.html").exists())

    def test_claims_and_scope(self):
        tour.create(self.dest)
        html = (self.dest / "StartHere.html").read_text()
        self.assertIn("no pass-rate difference", html)
        self.assertIn("Inspect the first error", html)
        self.assertIn("stdio", html)
        self.assertIn("installation instruction", html)
        self.assertNotIn("no observed advantage", html)

    def test_bare_scope(self):
        tour.create(self.dest)
        html = (self.dest / "StartHere.html").read_text()
        self.assertIn("without worked examples", html)
        for name, correct, manual in [("Bare", 3, 3), ("Approvals", 0, 2)]:
            self.assertIn('href="' + name + '.html"', html)
            choice, other = self.page(name)["score"]["runs"]
            self.assertTrue(choice["bare"])
            self.assertTrue(other["bare"])
            self.assertEqual(choice["totals"]["correct"], correct)
            self.assertEqual(other["totals"]["correct"], manual)
            self.assertEqual(choice["totals"]["automatic_correct"], 0)
        self.assertIn("0/32", html)
        self.assertIn("2/32", html)

    def test_manual_labels(self):
        tour.create(self.dest)
        page = (self.dest / "StartHere.html").read_text()
        self.assertIn("Bare manual</span><strong>3/12", page)
        self.assertIn("Planning manual</span><strong>7/12", page)
        self.assertIn("call stored code", page)
