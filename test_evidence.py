import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock

from genesis2 import evidence as e
from genesis2 import benchmark
from genesis2.broker import driver_id, text_id
from genesis2.isolation import Refused
from genesis2.supervisor import expected
from provider import DIGESTS
import engine
from test_broker import IMAGE, MODEL, LOCK

CONFIG = dict(
    worlds=1, generations=2, seed=7, workers=2, tries=2, select=True, budget=20
)


class FakeClient:
    def __init__(self, *a, **kw):
        self.model = a[2]
        self.driver = driver_id()
        self.requests = 0
        self.last_usage = None

    def ask(self, prompt, seed):
        self.requests += 1
        result = engine.demo(prompt, seed)
        return dict(
            **result,
            task_sha256=text_id(prompt),
            proof=dict(
                driver_sha256=driver_id(),
                image=IMAGE,
                policy="local-container-1",
                runtime=expected()["kernel"],
                removed=True,
            ),
            mode="benchmark",
            model=self.model,
            digest=DIGESTS[self.model],
            elapsed=0.01,
            model_tools=0,
            client_tools=0,
            seed=seed,
        )


class JournalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "new.jsonl"

    def test_journal(self):
        with e.Writer(self.path) as writer:
            writer.put({"a": 3})
            writer.put({"b": "field"})
            digest = writer.commit()
            with self.assertRaises(Refused):
                writer.put({"c": 1})
        original = self.path.read_bytes()
        with self.assertRaises(FileExistsError), e.Writer(self.path):
            self.fail()
        self.assertEqual(original, self.path.read_bytes())
        reader = e.Reader(io.BytesIO(original))
        self.assertEqual(reader.take(), {"a": 3})
        self.assertEqual(reader.take(), {"b": "field"})
        self.assertEqual(reader.finish(), digest)
        self.assertEqual(self.path.stat().st_mode & 0o077, 0)

    def test_frames(self):
        with e.Writer(self.path) as writer:
            writer.put({"a": 3})
            writer.put({"b": 5})
            writer.commit()
        raw = self.path.read_bytes()
        lines = raw.splitlines(keepends=True)
        for invalid in [
            raw.replace(b'"a":3', b'"a":4'),
            raw[:-1],
            raw + lines[-1],
            b"".join(lines[1:]),
            b"".join(lines[::-1]),
            raw + b"junk\n",
            b"{}\n",
            b"",
        ]:
            with self.subTest(n=len(invalid)), self.assertRaises(Refused):
                reader = e.Reader(io.BytesIO(invalid))
                reader.take()
                reader.take()
                reader.finish()

    def test_incomplete(self):
        with self.assertRaises(KeyboardInterrupt), e.Writer(self.path) as w:
            w.put({"header": 1})
            raise KeyboardInterrupt
        data = self.path.read_bytes()
        self.assertIn(b"KeyboardInterrupt", data)
        with self.assertRaises(Refused):
            r = e.Reader(io.BytesIO(data))
            r.take()
            r.finish()

    def trial(self):
        with patch.object(benchmark, "Broker", FakeClient):
            benchmark.run(self.path, MagicMock(), LOCK, MODEL, CONFIG, lambda r: None)

    def test_replay(self):
        self.trial()
        seen = []
        with patch.object(benchmark, "Broker", side_effect=AssertionError):
            header, digest = benchmark.verify(self.path, seen.append)
        self.assertEqual(header["identity"], LOCK)
        self.assertEqual(len(seen), 12)
        self.assertEqual(sum(r.get("ok", False) for r in seen), 10)
        self.assertEqual(len(digest), 64)

    def test_coherent_falsification(self):
        self.trial()
        events = [
            json.loads(line)["event"] for line in self.path.read_bytes().splitlines()
        ][:-1]
        for key, bad in [
            ("ok", False),
            ("bank", {}),
            ("used", ["missing"]),
            ("world", 7),
        ]:
            changed = copy.deepcopy(events)
            changed[1][key] = bad
            output = self.path.with_name(key)
            with e.Writer(output) as w:
                for row in changed:
                    w.put(row)
                w.commit()
            with self.subTest(key=key), self.assertRaises(Refused):
                benchmark.verify(output, lambda r: None)

    def test_cap_before_launch(self):
        with patch.object(benchmark, "Broker") as cls, self.assertRaises(ValueError):
            benchmark.run(
                self.path,
                MagicMock(),
                LOCK,
                MODEL,
                CONFIG | dict(budget=1),
                lambda r: None,
            )
        self.assertFalse(self.path.exists())
        cls.assert_not_called()
