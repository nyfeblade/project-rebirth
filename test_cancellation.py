"""Self-signalled stop probes. Signal tests never target another process."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from genesis2.evidence import Reader, opened
from genesis2.isolation import Refused

DRIVER = r"""
from genesis2 import cli
from genesis2.evidence import Writer
from test_supervisor import Lifecycle
from pathlib import Path
import signal,sys
# Simulate a foreground process even if the test runner is a background job.
signal.signal(signal.SIGINT,signal.default_int_handler)
signal.signal(signal.SIGTERM,signal.SIG_DFL)
signal.signal(signal.SIGHUP,signal.SIG_DFL)
sig=getattr(signal,sys.argv[1])
phase=sys.argv[2]
work=Path(sys.argv[3])
sys.argv=['genesis2','--json','qualify','unused']

if phase=='ignore':
    signal.signal(sig,signal.SIG_IGN)
elif phase=='alternate':
    signal.signal(sig,signal.default_int_handler)
elif phase=='custom':
    def custom(signum,frame): pass
    signal.signal(sig,custom)

before=signal.getsignal(sig)
def note(text):
    with (work/'notes').open('a') as f:print(text,file=f)

def job():
    if phase in ('ignore','custom','alternate'):
        assert signal.getsignal(sig) is before
        return
    test=Lifecycle()
    test.setUp()
    test.stuck=(phase=="failure")
    run=test.d.run.side_effect
    def observe(*args,**kw):
        if args[0]=='rm' and phase in ('failure','repeat'):
            signal.raise_signal(signal.SIGTERM)
            note('continued rm')
        if args[0]==phase:
            signal.raise_signal(sig)
            note('continued '+phase)
        return run(*args,**kw)
    test.d.run.side_effect=observe
    try:
        with Writer(work/'journal') as out:
            out.put(dict(test=True))
            with test.launch():
                note('authorized')
                if phase in ('active','repeat'):
                    signal.raise_signal(sig)
                note('after action')
            out.commit()
    finally:
        note(test.state)
        test.doCleanups()
cli.main=job
try:
    cli.entry()
finally:
    assert signal.getsignal(sig) is before
    note('restored')
"""


class Cancellation(unittest.TestCase):
    def probe(self, name, phase):
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run(
                [sys.executable, "-c", DRIVER, name, phase, folder],
                cwd=Path(__file__).parent,
                capture_output=True,
                timeout=10,
            )
            work = Path(folder)
            if phase in ("ignore", "custom", "alternate"):
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(
                    (work / "notes").read_text().splitlines(), ["restored"]
                )
                return
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertEqual(result.stderr, b"")
            report = json.loads(result.stdout)
            self.assertIs(report["ok"], False)
            notes = (work / "notes").read_text().splitlines()
            if phase == "failure":
                self.assertIn("cleanup unconfirmed for session", report["error"])
                self.assertEqual(notes[-3:], ["continued rm", "done", "restored"])
                return
            if phase == "repeat":
                self.assertIn("SIGTERM", report["error"])
                self.assertNotIn("continued rm", notes)
                self.assertEqual(notes[-2:], ["running", "restored"])
                return
            self.assertIn(name, report["error"])
            self.assertEqual(notes[-2:], ["absent", "restored"])
            if phase == "active":
                self.assertNotIn("after action", notes)
            else:
                self.assertIn("continued " + phase, notes)
                if phase == "create":
                    self.assertNotIn("authorized", notes)
            with opened(work / "journal") as file:
                reader = Reader(file)
                self.assertEqual(reader.take(), dict(test=True))
                with self.assertRaisesRegex(Refused, "aborted"):
                    reader.finish()

    def test_stops(self):
        for name in ("SIGINT", "SIGTERM", "SIGHUP"):
            for phase in ("active", "create", "rm", "ignore", "custom"):
                with self.subTest(name=name, phase=phase):
                    self.probe(name, phase)

    def test_other_handler(self):
        for name in ("SIGTERM", "SIGHUP"):
            with self.subTest(name=name):
                self.probe(name, "alternate")

    def test_repeat_after_unwinding(self):
        self.probe("SIGINT", "repeat")

    def test_failed_removal_has_priority(self):
        self.probe("SIGTERM", "failure")
