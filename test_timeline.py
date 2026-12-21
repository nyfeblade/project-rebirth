from pathlib import Path
import json
from unittest.mock import patch

from genesis2 import experiments as lab, timeline
from genesis2.evidence import Writer
from genesis2.isolation import Refused
from genesis2.transport import encode
from genesis2.world import World
from test_reports import Cases
from test_delivery import Builder, mission, CONFIG
from test_broker import LOCK, MODEL

EXAMPLES = Path(__file__).resolve().parent / "examples"


class Timeline(Cases):
    def test_prior_arms_and_coverage(self):
        self.run_fake()
        page = timeline.collect(self.log, world=2, start=5, limit=5)
        self.assertEqual(page["summary"]["calls"], 20)
        self.assertEqual(page["next"], 16)
        self.assertEqual(page["world"], 2)
        self.assertEqual([e["serial"] for e in page["events"]], [6, 7, 8, 9, 10])
        for event in page["events"]:
            a, b = [page["states"][event[k]] for k in ("before", "after")]
            if event["arm"] == "empty":
                self.assertEqual(a["cells"], [0] * 4096)
            if event["arm"] == "equipped":
                self.assertEqual(page["authors"][a["writers"][97]], "kit")
            if event["arm"] == "inherit":
                self.assertEqual(page["authors"][a["writers"][97]], "7")
            if event["arm"] != "train":
                self.assertEqual(a, b)
                self.assertFalse(event["retained"])
        self.assertNotIn("106101", encode(page).decode())
        self.assertNotIn("checks", page["events"][0]["task"])

    def test_confirmed_ancestry_and_memory(self):
        parent = EXAMPLES / "native" / "creation-claude.jsonl"
        source = EXAMPLES / "native" / "discover-1-opencode.jsonl"
        page = timeline.collect(source, parent=parent)
        self.assertEqual(page["summary"]["ancestry"], "verified")
        event = page["events"][0]
        self.assertEqual(event["output"], [-96])
        self.assertEqual(event["calls"][0]["address"], 100)
        self.assertEqual(
            event["reused"][0]["authors"], [page["summary"]["parent"]["digest"] + ":1"]
        )
        state = page["states"][event["before"]]
        self.assertEqual(state["cells"][100], 40)
        self.assertIsNone(event["passed"])
        with self.assertRaises(Refused):
            timeline.collect(source, parent=source)

    def test_delivery_and_task_secrecy(self):
        obj = mission()
        obj["steps"][1]["checks"][0][0]["input"] = [8965289]
        with patch.object(lab, "Broker", Builder):
            lab.run(self.log, None, LOCK, MODEL, CONFIG, obj)
        page = timeline.collect(self.log)
        self.assertNotIn("8965289", encode(page).decode())
        self.assertEqual(len(page["events"]), 4)
        build, empty, equipped, inherit = page["events"]
        self.assertTrue(build["retained"])
        self.assertFalse(empty["retained"])
        self.assertTrue(empty["committed"])
        self.assertNotEqual(empty["before"], empty["after"])
        self.assertEqual(build["after"], inherit["before"])
        self.assertTrue(inherit["retained"])
        self.assertTrue(inherit["locked"])
        self.assertFalse(inherit["passed"])
        self.assertEqual(inherit["task"]["objective"], "Emit running sum since start.")
        self.assertEqual(inherit["entry"], 0)
        self.assertNotIn("checks", inherit["task"])
        self.assertEqual(inherit["probes"], 2)

    def test_scope_matches_world_digest(self):
        self.run_fake()
        traces = []
        lab.replay(self.log, on_trace=lambda row, a, b: traces.append((row, a, b)))
        self.assertEqual(len(traces), 20)
        for row, a, b in traces:
            self.assertEqual(row["receipt"]["before"], a.identity())
            self.assertEqual(row["receipt"]["after"], b.identity())

    def test_negative_and_tool(self):
        self.fake_tools()
        page = timeline.collect(self.log)
        a, b, c = page["events"]
        self.assertEqual(a["after"], b["after"])
        self.assertEqual(b["after"], c["before"])
        self.assertIn("division", b["error"])
        self.assertIn(100, b["touched"])
        self.assertFalse(b["retained"])
        self.assertEqual(a["task"]["input"], [6])
        self.assertEqual(page["states"][a["before"]]["cells"], list(World().cells))

    def test_bad_ranges_and_suffix(self):
        self.run_fake()
        for opt in [
            dict(world=0),
            dict(world=3),
            dict(start=100),
            dict(start=0),
            dict(limit=0),
            dict(limit=257),
        ]:
            with self.assertRaises(Refused):
                timeline.collect(self.log, **opt)
        rows = [
            json.loads(line)["event"] for line in self.log.read_text().splitlines()
        ][:-1]
        rows[-2]["receipt"]["output"] = [111]
        other = self.base / "changed"
        with Writer(other) as w:
            for row in rows:
                w.put(row)
            w.commit()
        with self.assertRaises(Refused):
            timeline.collect(other, limit=1)
