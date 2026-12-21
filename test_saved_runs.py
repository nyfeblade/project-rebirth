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

    def test_three_native_harnesses(self):
        for client in CLIENTS:
            for task in ["first", "creation", "record"]:
                rows = []
                report = summarize(
                    ROOT / "native" / f"{task}-{client}.jsonl", observe=rows.append
                )
                self.assertEqual(report["client"], client)
                self.assertEqual(report["calls"], 3)
                self.assertEqual(report["prompt_version"], 3)
                self.assertEqual(report["arms"]["open"]["commits"], 3)
                self.assertIsNone(report["arms"]["open"]["passed"])
                if task == "creation":
                    self.assertEqual(rows[1]["receipt"]["output"], [210])
                    self.assertEqual(rows[1]["receipt"]["reused"][0]["authors"], ["1"])
                    self.assertEqual(rows[2]["receipt"]["reused"], [])
                    self.assertEqual(len(rows[2]["receipt"]["touched"]), 65)
                elif task == "first":
                    self.assertEqual([r["receipt"]["output"] for r in rows], [[21]] * 3)
                else:
                    self.assertEqual(report["worlds"][0]["occupied"], 3)
                    self.assertEqual(rows[-1]["receipt"]["output"], [12, 18, 5])

    def test_transfer_to_another_client(self):
        src = ROOT / "native" / "creation-claude.jsonl"
        for hint in ("none", "choice", "use"):
            for name in ("opencode", "codex"):
                log = ROOT / "native" / f"product-{hint}-{name}.jsonl"
                report = summarize(log, src)
                self.assertEqual(report["parent"]["at"], 1)
                self.assertEqual(report["ancestry"], "verified")
                self.assertEqual(report["arms"]["inherit"]["passed"], 1)
                self.assertEqual(report["arms"]["inherit"]["prior_calls"], 0)
                self.assertEqual(report["arms"]["inherit"]["private_prior_calls"], 0)
                self.assertEqual(report["arms"]["empty"]["passed"], 1)
                self.assertEqual(
                    report["arms"]["equipped"]["passed"], int(hint != "use")
                )

    def test_inherited_dispatch_across_clients(self):
        src = ROOT / "native" / "creation-claude.jsonl"
        for index, expected in enumerate([[21], [-96], [-96], [-96, 21]]):
            for client in ("stdio", "opencode", "messages"):
                rows = []
                report = summarize(
                    ROOT / "native" / f"discover-{index}-{client}.jsonl",
                    src,
                    observe=rows.append,
                )
                self.assertEqual(report["ancestry"], "verified")
                self.assertEqual(report["arms"]["open"]["prior_calls"], int(index > 0))
                self.assertEqual(rows[0]["receipt"]["output"], expected)
                if index > 0:
                    self.assertEqual(
                        rows[0]["receipt"]["reused"][0]["authors"],
                        [report["parent"]["digest"] + ":1"],
                    )
