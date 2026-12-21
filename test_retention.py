"""Check every cell of the published retention study, including both aborts."""

from collections import Counter
from itertools import product
from pathlib import Path
import unittest

from genesis2 import assessment, interactive, series
from genesis2.evidence import Reader, digest, opened, read_object
from genesis2.isolation import Refused
from genesis2.transport import decode

ROOT = Path(__file__).resolve().parent / "examples" / "retention"
FAILURES = {
    123: "7e6bb433ee6149f93ff51db42d2d9290785f931b7fd079e916d04591dc7ee53a",
    445: "6816bf6f55724fd06e74c06f8531b47a23353d7fb0719ac8b961b6a479919e8b",
}
VALUES = [[7, -2, 16], [86, 5, -9]]


class Retention(unittest.TestCase):
    def test_rejected(self):
        for seed, identity in FAILURES.items():
            path = ROOT / f"{seed}-order-cells-choice.aborted"
            with self.subTest(seed=seed):
                self.assertEqual(digest(path.read_bytes()), identity)
                with self.assertRaisesRegex(
                    Refused, "aborted run|invalid model result"
                ):
                    interactive.replay(path)
                with opened(path) as src:
                    reader = Reader(src)
                    meta = reader.take()
                    self.assertEqual(meta["config"]["seed"], seed)
                    self.assertIs(meta["config"]["choose_order"], True)
                    failure = reader.take()
                    self.assertIs(failure["failed"], True)
                    self.assertEqual(failure["attempts"], 1)
                    self.assertEqual(failure["unconfirmed"]["output"], 512)
                    with self.assertRaises(Refused):
                        decode(failure["unconfirmed"]["raw"].encode())
                    with self.assertRaisesRegex(Refused, "aborted run"):
                        reader.take()
                    self.assertEqual(src.read(), b"")

    def test_all_verified_results(self):
        total = {}
        seen = set()
        for seed, labels, context, mode in product(
            (123, 445),
            ("order", "label"),
            ("plain", "cells"),
            ("choice", "directed", "handoff"),
        ):
            if (labels, context, mode) == ("order", "cells", "choice"):
                continue
            handoff = mode == "handoff"
            base = f"{seed}-{labels}-{context}-{mode}"
            with self.subTest(name=base):
                path = ROOT / (base if handoff else base + ".jsonl")
                suffix = "series" if handoff else "session"
                sheet = read_object(ROOT / f"{labels}-{context}-{suffix}.json")
                tasks = [t for group in sheet["sessions"] for t in group]
                self.assertEqual([j["input"] for j in tasks], VALUES + [[], []])
                self.assertEqual(
                    [j["expect"] for j in tasks],
                    [None, None] + [dict(output=x, checks=[]) for x in VALUES],
                )
                result = assessment.assess(path, sheet)
                self.assertNotIn(result["digest"], seen)
                seen.add(result["digest"])
                for n in range(4 if handoff else 1):
                    meta = interactive.replay(
                        series.location(path, n + 1) if handoff else path
                    ).header
                    self.assertEqual(meta["identity"]["profile"]["name"], "claude")
                    self.assertEqual(meta["model"], "qwen3:8b")
                    self.assertEqual(meta["prompt_version"], 3)
                    self.assertEqual(meta["config"]["steps"], 3 if handoff else 10)
                    self.assertEqual(meta["config"]["seed"], seed + n * 3)
                    self.assertEqual(
                        meta["config"].get("choose_order", False), mode == "choice"
                    )
                stats = result["totals"]
                self.assertEqual(stats["scored"], 2)
                self.assertEqual(stats["prior_calls"], 0)
                total.setdefault(mode, Counter()).update(stats)
        self.assertEqual(len(seen), 22)
        for mode, expected in [
            ("directed", (32, 16, 2, 2)),
            ("handoff", (32, 16, 4, 4)),
            ("choice", (60, 12, 10, 0)),
        ]:
            counts = total[mode]
            self.assertEqual(
                tuple(
                    counts[k] for k in ("calls", "scored", "matched", "requires_memory")
                ),
                expected,
            )

    def test_open_work_in_choice_runs(self):
        counts = Counter()
        for path in ROOT.glob("*-choice.jsonl"):
            session = interactive.replay(path).session_summary
            self.assertIsNotNone(session)
            assert session is not None
            self.assertEqual(session["reason"], "limit")
            self.assertEqual(session["actions"], 10)
            self.assertTrue({3, 4}.issubset(session["completed"]))
            counts["runs"] += 1
            counts["open"] += len(session["pending"])
            counts["unstarted"] += session["unstarted"]
        self.assertEqual(counts, {"runs": 6, "open": 10, "unstarted": 4})
