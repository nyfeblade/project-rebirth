"""Frozen pilot examples must remain inspectable across future prompt changes."""

from pathlib import Path
import unittest

from genesis2.reports import compare, summarize

ROOT = Path(__file__).resolve().parent / "examples"
CLIENTS = ("claude", "codex", "opencode")


class SavedRuns(unittest.TestCase):
    def test_baselines(self):
        for name, calls, tokens in [("workshop", 8, 3984), ("revisions", 18, 14358)]:
            folder = ROOT / name
            report = compare([folder / (c + ".jsonl") for c in CLIENTS])
            for client, run in zip(CLIENTS, report["runs"], strict=True):
                self.assertEqual(run["client"], client)
                self.assertEqual(run["calls"], calls)
                self.assertEqual(sum(s["tokens"] for s in run["arms"].values()), tokens)
                self.assertEqual(run["arms"]["inherit"]["passed"], 0)
                self.assertEqual(run["worlds"][0]["occupied"], 0)

    def test_branch(self):
        root = ROOT / "workshop"
        r = summarize(root / "branch.jsonl", root / "claude.jsonl")
        self.assertEqual(r["ancestry"], "verified")
        self.assertEqual(r["worlds"][0]["occupied"], 17)
        self.assertEqual(r["arms"]["open"]["prior_calls"], 0)

    def test_dispatch(self):
        for i in (1, 2, 3):
            result = summarize(ROOT / "dispatch" / f"session-{i}.jsonl")
            self.assertEqual(result["calls"], 4)
            self.assertEqual(result["arms"]["open"]["commits"], 4)
            self.assertIsNone(result["arms"]["open"]["passed"])
            self.assertEqual(result["worlds"][0]["occupied"], 0)
