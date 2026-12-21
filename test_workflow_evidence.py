"""Public record of both successes and failures in supervised development trials."""

import unittest
from pathlib import Path

from genesis2 import reports, experiments, workflows

ROOT = Path(__file__).resolve().parent / "examples"
COSTS = ROOT / "workflows"
PARENT = ROOT / "native" / "creation-claude.jsonl"


class Evidence(unittest.TestCase):
    def verify(self, kind):
        path = COSTS / f"{kind}-claude.jsonl"
        parent = PARENT if kind == "inherited" else None
        rows = []
        report = reports.summarize(path, parent, observe=rows.append)
        self.assertEqual(report["client"], "claude")
        self.assertEqual(report["model"], "qwen3:8b")
        self.assertEqual(report["prompt_version"], 3)
        self.assertEqual(report["format"], "genesis-workflow-v1")
        self.assertEqual(report["ancestry"], "verified" if parent else "root")
        study = workflows.build(
            "rotation" if kind == "rotation" else "orders",
            397,
            4096 if kind == "free" else 12,
        )
        self.assertEqual(
            experiments.replay(path, parent_path=parent).header["mission"], study
        )
        for arm in ("inherit", "empty", "equipped"):
            cost = report["workflow_cost"][arm]
            stats = report["arms"][arm]
            self.assertEqual(stats["tasks"], 6)
            self.assertEqual(stats["private_prior_calls"], 0)
            self.assertEqual(stats["prior_calls"], 0)
            self.assertEqual(stats["passed"], 6 if kind == "free" else 0)
            self.assertEqual(stats["over_limit"], 0 if kind == "free" else 12)
            self.assertEqual(stats["probes_passed"], 42 if kind == "free" else 0)
            self.assertEqual(cost["unmeasured"], 0)
        self.assertEqual(
            report["workflow_cost"]["inherit"]["tokens"],
            report["token_cost_with_training"],
        )
        return rows, report

    def test_unrestricted(self):
        rows, r = self.verify("free")
        self.assertEqual(len(rows), 19)
        self.assertEqual(r["workflow_cost"]["empty"]["source_bytes"], 138)
        self.assertEqual(r["workflow_cost"]["inherit"]["source_bytes"], 161)
        self.assertEqual(r["workflow_cost"]["equipped"]["source_bytes"], 173)
        self.assertEqual(r["workflow_cost"]["inherit"]["tokens"], 3706)
        self.assertEqual(r["workflow_cost"]["empty"]["tokens"], 3135)

    def test_tight(self):
        for kind in ("capped", "inherited", "rotation"):
            with self.subTest(kind=kind):
                rows, r = self.verify(kind)
                self.assertEqual(len(rows), 39 if kind == "rotation" else 37)
                self.assertEqual(r["workflow_cost"]["inherit"]["writes"], 0)
                for x in rows:
                    if x["arm"] != "prepare":
                        self.assertEqual(x["receipt"]["fuel"], 0)
                        self.assertFalse(x["receipt"]["retained"])
                self.assertEqual(
                    r["worlds"][0]["occupied"], 64 if kind == "inherited" else 0
                )
