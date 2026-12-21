import base64
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from genesis2 import cli, stream
from genesis2.evidence import digest
from genesis2.isolation import Refused
from genesis2.transport import encode
from test_broker import LOCK, MODEL
from test_stream import Client
from test_stream_core import raw

ATTACK = '</template></script><img src="https://invalid.invalid" onerror="throw 1">'
PLAN = dict(
    version=1,
    name="example",
    blocks=[
        dict(goal=ATTACK, inputs=[[1], [2], [3]]),
        dict(goal="A second assignment.", inputs=[[9]]),
    ],
)
ANSWERS = dict(version=1, plan=PLAN, outputs=[[2], [3], [4], [9]])
SETUP = "(store 0 (out (+ (in 0) 1)))"


class ScorePage(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.sheet = self.root / "answers"
        self.sheet.write_bytes(encode(ANSWERS))
        self.page = self.root / "comparison.html"
        self.free = self.make("free", [raw(SETUP), "{}"])
        self.manual = self.make(
            "manual",
            [raw("(out 2)"), raw("(out 3)"), raw("(out 8)"), raw("(out 9)")],
            True,
        )

    def make(self, name, programs, manual=False, plan=PLAN):
        src = self.root / name
        meta = stream.header(LOCK, MODEL, plan, manual=manual, seed=37)
        with patch.object(stream, "Broker", return_value=Client(programs)):
            stream.run(src, None, meta)
        return src

    def render(self, source, other=None):
        output = io.StringIO()
        with (
            redirect_stdout(output),
            patch.object(cli, "Docker", side_effect=AssertionError),
        ):
            cli.main(
                [
                    "--json",
                    "score-stream",
                    str(source),
                    str(self.sheet),
                    "--html",
                    str(self.page),
                ]
                + (["--against", str(other)] if other else [])
            )
        data = json.loads(output.getvalue())
        self.assertTrue(data["html_created"])
        self.assertNotIn('"trace"', output.getvalue())
        return data

    def decode(self):
        doc = self.page.read_text()
        self.assertNotIn("invalid.invalid", doc)
        self.assertNotIn(str(self.root), doc)
        self.assertNotIn("unsafe-inline", doc)
        self.assertNotIn(".innerHTML", doc)
        self.assertIn("default-src 'none'", doc)
        for tag in ("style", "script"):
            items = re.findall(f"<{tag}>(.*?)</{tag}>", doc, re.S)
            self.assertEqual(len(items), 1)
            computed = base64.b64encode(
                hashlib.sha256(items[0].encode()).digest()
            ).decode()
            self.assertIn(f"{tag}-src 'sha256-{computed}'", doc)
        match = re.search('<template id="payload">([A-Za-z0-9+/=]+)</template>', doc)
        assert match is not None
        return json.loads(base64.b64decode(match[1], validate=True))

    def test_page_compares_verified_outputs(self):
        result = self.render(self.free, self.manual)
        self.assertEqual(self.page.stat().st_mode & 0o777, 0o600)
        page = self.decode()
        self.assertEqual(page["plan"], PLAN)
        self.assertEqual(page["score"]["comparison"], result["comparison"])
        self.assertEqual(page["score"]["sheet_digest"], digest(encode(ANSWERS)))
        rows = page["score"]["runs"][0]["requests"]
        self.assertEqual(rows[0]["trace"]["program"], SETUP)
        self.assertEqual(rows[1]["trace"]["program"], "(out (+ (in 0) 1))")
        self.assertEqual(rows[1]["trace"]["writer"], "1")
        self.assertFalse(rows[1]["inference"])
        self.assertEqual(rows[1]["handler"], 0)
        self.assertTrue(rows[3]["trace"]["errors"])
        original = self.page.read_bytes()
        with self.assertRaises(FileExistsError):
            self.render(self.manual)
        self.assertEqual(self.page.read_bytes(), original)

    def test_single_and_long_code(self):
        big = self.make("long", [raw(SETUP.ljust(4096)), raw("100")])
        self.render(big)
        page = self.decode()
        self.assertIsNone(page["score"]["comparison"])
        trace = page["score"]["runs"][0]["requests"][0]["trace"]
        self.assertEqual(len(trace["program"]), 700)
        self.assertEqual(trace["length"], 4096)

    def test_source_or_pair_rejected_before_creation(self):
        with self.assertRaises(Refused):
            self.render(self.free, self.free)
        self.assertFalse(self.page.exists())
        self.manual.write_bytes(self.manual.read_bytes()[:-8])
        with self.assertRaises(Refused):
            self.render(self.free, self.manual)
        self.assertFalse(self.page.exists())

    def test_show_pre_call_source_and_first_author_on_replacement(self):
        first = "(store 101 (do (store 101 (out 88)) (out 6)))"
        src = self.make("rewritten", [raw(first), raw("(out 9)")])
        self.render(src)
        rows = self.decode()["score"]["runs"][0]["requests"]
        self.assertEqual(rows[0]["actual"], [6])
        self.assertEqual(rows[1]["trace"]["program"], "(out 88)")
        self.assertEqual(rows[1]["trace"]["writer"], "1")

    def test_keep_unrelated_cell_bytes_out_of_export(self):
        src = self.make(
            "data",
            [raw("(do (store 999 (out 77777)) (store 18 (out 9)))"), raw("(out 1)")],
        )
        self.render(src)
        rows = self.decode()["score"]["runs"][0]["requests"]
        self.assertEqual(rows[1]["trace"]["program"], "(out 9)")
        self.assertNotIn("77777", str(rows[1]))

    def test_active_worker_overwrites_itself_during_unattended_request(self):
        first = "(store 40 (if (= (in 0) 2) (do (store 40 (out 11)) (out 3)) (out 2)))"
        self.render(self.make("swap", [raw(first), raw("(out 9)")]))
        rows = self.decode()["score"]["runs"][0]["requests"]
        self.assertIn("(store 40 (out 11))", rows[1]["trace"]["program"])
        self.assertEqual(rows[1]["trace"]["writer"], "1")
        self.assertEqual(rows[1]["actual"], [3])
        self.assertEqual(rows[2]["trace"]["program"], "(out 11)")
        self.assertEqual(rows[2]["trace"]["writer"], "2")
        self.assertEqual(rows[2]["actual"], [11])

    def test_redact_syntax_errors_but_keep_vm_fault_programs(self):
        source = self.make(
            "bad",
            [
                raw("invalid-private-canary"),
                raw("(out 1"),
                raw("(/ 1 0)"),
                raw("(out 1)"),
            ],
        )
        self.render(source)
        rows = self.decode()["score"]["runs"][0]["requests"]
        self.assertNotIn("invalid-private-canary", json.dumps(rows))
        self.assertEqual(
            [row["trace"]["program"] for row in rows], ["", "", "(/ 1 0)", "(out 1)"]
        )
        self.assertEqual([row["trace"]["length"] for row in rows], [0, 0, 7, 7])
