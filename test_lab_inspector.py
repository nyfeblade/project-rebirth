import json
import tempfile
import unittest
from pathlib import Path

from genesis2.lab import config, run
from genesis2.labmonitor import Inspector


class Inspection(unittest.TestCase):
    def test_control(self):
        with tempfile.TemporaryDirectory() as tmp:
            events = run(config("fixture", jobs=3, arms="B"), Path(tmp) / "log")
        view = Inspector()
        rows = [view.add(r) for r in events]
        self.assertNotIn("trace", events[1])
        self.assertNotIn("inherited", rows[1]["trace"])
        self.assertEqual(rows[2]["trace"]["inherited"]["job"], 1)
        self.assertEqual(rows[2]["trace"]["inherited"]["address"], 0)
        self.assertIn("for v in inp", rows[2]["trace"]["inherited"]["source"])
        self.assertTrue(rows[1]["trace"]["writes"])
        self.assertEqual(rows[3]["trace"]["writes"], [])

    def test_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            events = run(config("fixture", jobs=2, arms="C"), Path(tmp) / "log")
        view = Inspector()
        rows = [view.add(r) for r in events]
        self.assertNotIn("inherited", rows[2]["trace"])
        self.assertTrue(rows[2]["trace"]["writes"])


class Poll(unittest.TestCase):
    def test_incremental(self):
        from urllib.request import urlopen

        from genesis2.watch import Watch

        with Watch() as w:
            w.emit(dict(kind="start"))
            w.emit(dict(kind="action", arm="A"))
            with urlopen(w.url + "events/1") as f:
                self.assertEqual(json.load(f), [dict(kind="action", arm="A")])
            with urlopen(w.url + "events/2") as f:
                self.assertEqual(json.load(f), [])
            w.emit(dict(kind="end", complete=True))
            with urlopen(w.url + "events/2") as f:
                self.assertTrue(json.load(f)[0]["complete"])
            self.assertTrue(w.delivered.wait(timeout=1))


class Files(unittest.TestCase):
    def test_rejected_command_does_not_hide_source(self):
        from genesis2.lab import Workspace, evaluate

        with Workspace("B") as w:
            view = Inspector()
            for j, src in enumerate(
                ['save(10,"out(9)")', "@read missing", "call(10)"], 1
            ):
                row = evaluate(w, src, [([], [9])])
                result = view.add(
                    dict(row, kind="action", program=src, arm="B", job=j, inputs=[])
                )
            self.assertEqual(result["trace"]["inherited"]["job"], 1)
