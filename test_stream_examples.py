"""The public record includes every client, condition and diagnostic."""

from pathlib import Path
from unittest import TestCase

from genesis2 import evidence, stream_score

ROOT = Path(__file__).parent / "examples" / "streams"
CLIENTS = ("claude", "pi", "stdio", "wrapped", "opencode", "codex")


def answers(name):
    sheet = evidence.read_object(ROOT / (name + "-answers.json"))
    plan = evidence.read_object(ROOT / (name + ".json"))
    assert sheet["plan"] == plan
    blocks = plan["blocks"]
    desired = [[a * b] for a, b in blocks[0]["inputs"]]
    desired.extend(vec[::-1] for vec in blocks[1]["inputs"])
    assert sheet["outputs"] == desired
    return sheet


class StreamExamples(TestCase):
    def test_panel(self):
        observed = set()
        for name, mode, baseline, expected in (
            (
                "service",
                "choice",
                "manual",
                [(7, 0, 12, 0, 7586, 138, 0), (7, 0, 12, 3, 6349, 92, 0)],
            ),
            (
                "guided",
                "guided",
                "guided_manual",
                [(12, 10, 2, 0, 1366, 1697, 10), (12, 0, 12, 0, 6589, 138, 0)],
            ),
        ):
            sheet = answers(name)
            for client in CLIENTS:
                paths = [
                    ROOT / "journals" / f"{client}-{suffix}.jsonl"
                    for suffix in (mode, baseline)
                ]
                result = stream_score.score(paths[0], sheet, paths[1])
                for run, metrics in zip(result["runs"], expected, strict=True):
                    observed.add(run["digest"])
                    self.assertEqual(
                        run["identity"]["profile"]["name"],
                        {"stdio": "stdio_demo", "wrapped": "packaged_claude"}.get(
                            client, client
                        ),
                    )
                    self.assertEqual(run["seed"], 125)
                    self.assertEqual(run["model"], "qwen3:8b")
                    self.assertEqual(
                        tuple(
                            run["totals"][k]
                            for k in (
                                "correct",
                                "automatic_correct",
                                "calls",
                                "failed",
                                "tokens",
                                "fuel",
                                "prior_calls",
                            )
                        ),
                        metrics,
                    )
        self.assertEqual(len(observed), 24)

    def test_diagnostics(self):
        folder = ROOT / "diagnostics"
        for trial, correct, calls in (
            ("free", 9, 12),
            ("manual", 8, 12),
            ("install", 12, 2),
            ("recover", 2, 4),
        ):
            sheet = evidence.read_object(folder / (trial + ".json"))
            result = stream_score.score(folder / (trial + ".jsonl"), sheet)
            run = result["runs"][0]
            self.assertEqual(run["seed"], 775)
            self.assertEqual(run["totals"]["correct"], correct)
            self.assertEqual(run["totals"]["calls"], calls)

    def test_planned_pairs(self):
        sheet = answers("service")
        folder = ROOT / "planning"
        for order in ("once-first", "batch-first"):
            paired = stream_score.score(
                folder / (order + ".jsonl"),
                sheet,
                folder / (order + "-manual.jsonl"),
                explain=True,
            )
            agent, manual = paired["runs"]
            for run in paired["runs"]:
                self.assertEqual(run["order"], order)
                self.assertEqual(run["seed"], 125)
                self.assertEqual(run["identity"]["profile"]["name"], "claude")
            self.assertEqual(agent["totals"]["planning_calls"], 2)
            self.assertEqual(agent["totals"]["calls"], 4)
            self.assertEqual(agent["totals"]["tokens"], 1703)
            self.assertEqual(agent["totals"]["correct"], 12)
            self.assertEqual(agent["totals"]["automatic_correct"], 10)
            self.assertEqual(manual["totals"]["correct"], 7)
            self.assertEqual(manual["totals"]["calls"], 12)
            self.assertEqual(manual["totals"]["planning_calls"], 0)
            self.assertEqual(manual["totals"]["tokens"], 6349)
            self.assertEqual(paired["comparison"]["manual_minus_choice"]["fuel"], -1605)
            self.assertEqual(
                paired["comparison"]["manual_minus_choice"]["transactions"], -2
            )
            for i, row in enumerate(agent["requests"]):
                self.assertEqual(row["strategy"], "batch")
                if i in (0, 6):
                    self.assertEqual(row["route"], "install")
                    self.assertEqual(row["planning"]["seed"], 137 + i // 6)
                    self.assertTrue(
                        row["planning"]["cue"].startswith("Install a program")
                    )
                else:
                    self.assertEqual(row["route"], "automatic")
                    self.assertEqual(row["calls"], 0)
                    self.assertIsNone(row["planning"])
