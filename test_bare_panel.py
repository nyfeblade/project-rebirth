"""Check the four paired no-demonstration runs and the approval oracle."""

from pathlib import Path
from unittest import TestCase
from genesis2 import evidence, stream, stream_score

ROOT = Path(__file__).parent / "examples"
DIR = ROOT / "bare"
LABELS = ("choice", "manual")


class BarePanel(TestCase):
    def test_oracle(self):
        plan = evidence.read_object(DIR / "approvals.json")
        sheet = evidence.read_object(DIR / "approvals-answers.json")
        self.assertEqual(plan, sheet["plan"])
        prices = {}
        outputs = []
        self.assertEqual(len(plan["blocks"]), 4)
        for i, job in enumerate(plan["blocks"]):
            self.assertEqual(len(job["inputs"]), 8)
            for vector in job["inputs"]:
                if i == 0:
                    key, amount = vector
                    self.assertNotIn(key, prices)
                    prices[key] = amount
                    outputs.append([amount])
                elif i == 2:
                    new, old, adjustment = vector
                    self.assertNotIn(new, prices)
                    prices[new] = prices[old] + adjustment
                    outputs.append([prices[new]])
                else:
                    self.assertEqual(len(vector), 1 if i == 1 else 2)
                    outputs.append([prices[key] for key in vector])
        self.assertEqual(outputs, sheet["outputs"])

    def test_replay(self):
        manifests = set()
        for name, seed, n in [("service", 125, 12), ("approvals", 7326, 32)]:
            sheet = evidence.read_object(
                (DIR if name == "approvals" else ROOT / "streams")
                / (name + "-answers.json")
            )
            paths = [DIR / (name + "-" + label + ".jsonl") for label in LABELS]
            result = stream_score.score(paths[0], sheet, paths[1])
            for path, row, label in zip(paths, result["runs"], LABELS, strict=True):
                meta = stream.replay(path).header
                manifests.add(
                    (meta["driver"], meta["digest"], meta["identity"]["image"])
                )
                self.assertEqual(meta["identity"]["profile"]["name"], "claude")
                self.assertEqual(meta["model"], "qwen3:8b")
                self.assertEqual(row["prompt_version"], 4)
                self.assertIs(row["bare"], True)
                self.assertEqual(row["mode"], label)
                self.assertEqual(row["seed"], seed)
                self.assertEqual(row["repairs"], int(name == "approvals"))
                self.assertIsNone(row["order"])
                t = row["totals"]
                self.assertEqual(t["planning_calls"], 0)
                self.assertEqual(t["correct"] + t["failed"] + t["wrong"], n)
                self.assertEqual(t["calls"], n - t["automatic"] + t["repair_calls"])
        self.assertEqual(len(manifests), 1)

    def test_failures_visible(self):
        expected = {
            "service-choice": (3, 0, 9, 12, 6400, 62, 8),
            "service-manual": (3, 1, 8, 12, 5854, 28, 8),
            "approvals-choice": (0, 0, 32, 64, 37986, 720, 21),
            "approvals-manual": (2, 2, 28, 63, 34535, 89, 17),
        }
        for stem, want in expected.items():
            path = DIR / (stem + ".jsonl")
            rows = []
            result = stream.replay(path, rows.append)
            self.assertFalse(any(result.worlds[0].cells))
            self.assertFalse(any(r["receipt"]["touched"] for r in rows))
            self.assertFalse(any(r["route"] == "automatic" for r in rows))
            job = stem.split("-")[0]
            sheet = evidence.read_object(
                (DIR if job == "approvals" else ROOT / "streams")
                / (job + "-answers.json")
            )
            run = stream_score.score(path, sheet)["runs"][0]
            totals = run["totals"]
            observed = tuple(
                totals[key]
                for key in ("correct", "wrong", "failed", "calls", "tokens", "fuel")
            )
            single = sum(
                r["receipt"]["error"] == "expected exactly one expression" for r in rows
            )
            self.assertEqual((*observed, single), want)

    def test_initial_repairs(self):
        explanation = (DIR / "README.md").read_text()
        self.assertIn("after a repair on each", explanation)
        rows = []
        stream.replay(DIR / "approvals-manual.jsonl", rows.append)
        for request, expected in zip(rows[:2], [78, 106], strict=True):
            self.assertEqual(
                [d["error"] for d in request["drafts"]],
                ["expected exactly one expression"],
            )
            self.assertEqual(request["receipt"]["output"], [expected])
