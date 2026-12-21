"""Preserve observed v4 decisions, including false declarations of completion."""

import json
from pathlib import Path
import unittest

from genesis2 import reports

ROOT = Path(__file__).resolve().parent / "examples"
CLIENTS = dict(
    claude="claude",
    codex="codex",
    opencode="opencode",
    pi="pi",
    messages="wrapped_cli",
    stdio="stdio_demo",
)


class AgendaEvidence(unittest.TestCase):
    def panel(self, name, source):
        queue = json.loads((ROOT / source).read_text())
        for label, client in CLIENTS.items():
            path = ROOT / "agenda" / f"{name}-{label}.jsonl"
            rows = []
            study = reports.summarize(path, observe=rows.append)
            self.assertEqual(study["format"], "genesis-tools-v4")
            self.assertEqual(study["client"], client)
            self.assertEqual(study["model"], "qwen3:8b")
            self.assertEqual(study["prompt_version"], 3)
            self.assertEqual(
                study["config"], dict(queue=queue, seed=991, steps=6, choose_order=True)
            )
            self.assertIsNone(study["arms"]["open"]["passed"])
            self.assertEqual(study["arms"]["open"]["prior_calls"], 0)
            yield study["session"], [r["receipt"] for r in rows]

    def test_numeric_values_without_output(self):
        for session, receipts in self.panel("tickets", "tickets.json"):
            self.assertEqual(session["order"], [1, 2, 3])
            self.assertEqual(session["completed"], [1, 2, 3])
            self.assertEqual(session["reason"], "declared")
            self.assertEqual([r["value"] for r in receipts], [84, -36, 77])
            self.assertEqual([r["output"] for r in receipts], [[], [], []])

    def test_switching_before_completion(self):
        for session, receipts in self.panel("reverse", "choice/reverse-free.json"):
            self.assertEqual(session["order"], [1, 2, 3, 1, 2, 1])
            self.assertEqual(session["completed"], [3, 2])
            self.assertEqual(session["pending"], [1])
            self.assertEqual(session["reason"], "limit")
            self.assertTrue(receipts[0]["changed"])
            self.assertEqual(
                [r["output"] for r in receipts],
                [[], [7, 4, -5], [17, -3, 2], [1, 3, 8], [-5, 4, 7], [1, 3, 8]],
            )
