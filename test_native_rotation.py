"""Audit the matched handoffs without launching clients or inspecting private cases."""

from hashlib import sha256
from pathlib import Path
import unittest

from genesis2 import assessment, evidence, interactive, series

ROOT = Path(__file__).parent / "examples" / "rotation"
DRIVER = "4c4fc92ad019e62859611c2aa466fcee6a7b1828c4e1b426b1ae99fc64cbe911"
CLIENTS = ["claude", "codex", "opencode", "pi", "stdio_demo", "packaged_claude"]


class Rotation(unittest.TestCase):
    def test_inputs(self):
        plan = evidence.read_object(ROOT / "plan.json")
        sheet = evidence.read_object(ROOT / "answers.json")
        self.assertEqual(
            sha256((ROOT / "plan.json").read_bytes()).hexdigest(),
            "8f4bec1f34e59a6f1f3109c805dc87382b0d8489932082a50b4f990f0e36e450",
        )
        self.assertEqual(
            sha256((ROOT / "answers.json").read_bytes()).hexdigest(),
            "454847e93aa51b61fbdac49957d4e73abdd0bee78bf8b47fb26e61605deb2ca9",
        )
        table = {}
        for a, b in zip(plan["sessions"], sheet["sessions"], strict=True):
            for job, answer in zip(a["tasks"], b, strict=True):
                values = job["input"]
                if "approves" in job["goal"]:
                    table[values[0]] = values[1]
                    values = values[:1]
                elif "new approval" in job["goal"]:
                    table[values[0]] = table[values[1]] + values[2]
                    values = values[:1]
                target = [table[i] for i in values]
                self.assertEqual(
                    answer, job | dict(expect=dict(output=target, checks=[]))
                )

    def test_matched_conditions(self):
        reference = None
        for label, version in [("bare", 4), ("original", 1), ("diagnostic", 3)]:
            with self.subTest(label=label):
                folder = ROOT / label
                with evidence.opened(folder / series.INDEX) as src:
                    record = evidence.Reader(src).take()
                self.assertEqual(record.pop("prompt_version"), version)
                self.assertEqual(
                    record["plan"], evidence.read_object(ROOT / "plan.json")
                )
                if reference is None:
                    reference = record
                self.assertEqual(reference, record)
                data = series.replay(folder)
                self.assertEqual(data["seed"], 481)
                self.assertEqual(data["model"], "qwen3:8b")
                self.assertEqual(data["driver"], DRIVER)
                self.assertEqual(data["clients"], CLIENTS)
                self.assertEqual(data["max_calls"], 20)
                self.assertEqual(
                    [row["seed"] for row in data["sessions"]],
                    [481, 483, 487, 491, 493, 497],
                )
                result = assessment.assess(
                    folder, evidence.read_object(ROOT / "answers.json")
                )
                self.assertEqual(result["totals"]["scored"], 12)
                self.assertEqual(result["digest"], data["digest"])
                for key in ("calls", "tokens", "fuel", "prior_calls"):
                    self.assertEqual(result["totals"][key], data["totals"][key])

    def test_results(self):
        for label, expected in {
            "bare": (0, 19, 10, 10852, 154),
            "original": (1, 18, 14, 9393, 51),
            "diagnostic": (1, 16, 16, 9073, 107),
        }.items():
            with self.subTest(label=label):
                path = ROOT / label
                totals = series.replay(path)["totals"]
                result = assessment.assess(
                    path, evidence.read_object(ROOT / "answers.json")
                )
                matched = [j for j in result["jobs"] if j["status"] == "match"]
                self.assertTrue(
                    all(
                        j["session"] == j["job"] == 1 and j["blank"]["match"]
                        for j in matched
                    )
                )
                self.assertEqual(result["totals"]["requires_memory"], 0)
                self.assertEqual(totals["vm_returned"], 0)
                self.assertEqual(
                    (
                        len(matched),
                        totals["calls"],
                        totals["commits"],
                        totals["tokens"],
                        totals["fuel"],
                    ),
                    expected,
                )
        self.assertIn("0/10", (ROOT / "README.md").read_text())

    def test_live_quickstart(self):
        rows = []
        data = interactive.replay(ROOT / "total.jsonl", rows.append)
        self.assertEqual(data.header["driver"], DRIVER)
        self.assertEqual(data.header["prompt_version"], 4)
        self.assertEqual(len(rows), 4)
        self.assertFalse(any(data.worlds[0].cells))
        for row in rows:
            self.assertEqual(row["receipt"]["output"], [7] + [0] * 9)
            self.assertFalse(row["receipt"]["touched"])

    def test_failed_revision_travels(self):
        folder = ROOT / "bare"
        members = []
        for n in range(1, 7):
            events = []
            state = interactive.replay(series.location(folder, n), events.append)
            members.append((events, state.worlds[0]))
        for event in members[0][0]:
            self.assertEqual(
                event["receipt"]["error"], "expected exactly one expression"
            )
            self.assertFalse(event["receipt"]["committed"])
        self.assertFalse(any(members[1][1].cells))
        third = members[2][0][0]
        self.assertEqual(third["receipt"]["output"], [8])
        self.assertEqual(third["receipt"]["touched"], [11])
        self.assertEqual(members[2][1].cells[11], 8)
        self.assertEqual(members[2][1].cells[37], 0)
        sixth = members[5][0][0]
        self.assertEqual(sixth["program"], "(out (get 11))")
        self.assertEqual(sixth["receipt"]["output"], [8])
        self.assertEqual(members[5][1].cells, members[2][1].cells)
        self.assertEqual(sum(bool(x) for x in members[5][1].cells), 1)
