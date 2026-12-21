"""Regrade all named-version experiments. VM return values aren't output."""

from collections import Counter
from itertools import product
from pathlib import Path
from unittest import TestCase
from genesis2 import assessment, evidence, interactive

ROOT = Path(__file__).parent / "examples" / "versions"


class NamedRecall(TestCase):
    def test_episodes(self):
        seen = set()
        for variant, seeds, observations in (
            ("memory", (753, 1512), (67, 13, 16, 0, 0, 5)),
            ("address", (1197, 1469), (112, 84, 16, 8, 8, 16)),
        ):
            counts = Counter()
            calls = Counter()
            for seed, a, b in product(seeds, range(2), range(2)):
                key = f"{seed}-{a}-{b}"
                path = ROOT / variant / key
                plan = evidence.read_object(path.with_name(key + "-plan.json"))
                rubric = evidence.read_object(path.with_name(key + "-rubric.json"))
                result = assessment.assess(path, rubric)
                seen.add(result["digest"])
                self.assertEqual(len(plan["sessions"]), 7)
                self.assertEqual(len(result["jobs"]), 7)
                for pos, job in enumerate(result["jobs"]):
                    session = plan["sessions"][pos]
                    self.assertEqual(session["steps"], 3)
                    actual = rubric["sessions"][pos][0]
                    self.assertEqual(
                        session["tasks"],
                        [dict(goal=actual["goal"], input=actual["input"])],
                    )
                    rows = []
                    interactive.replay(path / f"{pos + 1:03}.jsonl", rows.append)
                    counts["calls"] += len(rows)
                    counts["faults"] += sum(
                        not row["receipt"]["committed"] for row in rows
                    )
                    self.assertEqual(job["prior_calls"], 0)
                    calls.update(
                        (call["origin"], call["ok"], call["error"])
                        for row in rows
                        for call in row["receipt"]["calls"]
                    )
                    if pos in (0, 1, 3):
                        self.assertEqual(actual["expect"]["output"], [])
                        continue
                    target = plan["sessions"][{2: 0, 4: 3, 5: 1, 6: 0}[pos]]["tasks"][
                        0
                    ]["input"]
                    self.assertEqual(actual["expect"]["output"], target)
                    self.assertEqual(
                        job["status"] == "match",
                        variant == "address" and (a, b) == (0, 1),
                    )
                    if job["status"] == "match":
                        counts["matches"] += 1
                        counts["depends"] += not job["blank"]["match"]
                    if job["action"]:
                        counts["internal"] += (
                            rows[job["action"] - 1]["receipt"]["value"] == target[0]
                        )
                    else:
                        counts["unfinished"] += 1
            self.assertEqual(
                calls,
                {("inherited", False, "input index out of range"): 4}
                if variant == "memory"
                else {("invalid", False, "call address out of range"): 30},
            )
            self.assertEqual(
                tuple(
                    counts[k]
                    for k in (
                        "calls",
                        "faults",
                        "internal",
                        "matches",
                        "depends",
                        "unfinished",
                    )
                ),
                observations,
            )
        self.assertEqual(len(seen), 16)
