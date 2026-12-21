from unittest import TestCase
from qa import repair_panel as panel


class Panel(TestCase):
    def test_independent_answers(self):
        for name, inputs, expect in [
            ("product", [[7], [1, 8]], [[7], [8]]),
            ("reverse", [[4, 8], [2]], [[8, 4], [2]]),
            ("sum", [[4, -8], []], [[-4], [0]]),
            ("divide", [[-9, 2], [13, -3], [1, 0]], [[-4], [-4], [0]]),
            ("balance", [[5], [-9], [0]], [[5], [-4], [-4]]),
            ("versions", [[8, 2], [9, -5], [8]], [[2], [-5], [2]]),
        ]:
            self.assertEqual(panel.oracle(name, inputs), expect)

    def test_fixtures(self):
        collection = panel.audit()
        self.assertEqual(len(collection), 24)
        signatures = set()
        for row in collection:
            for condition in ["plain", "retry"]:
                run = row[condition]
                signatures.add(run["digest"])
                self.assertEqual(run["requests"], 8)
                self.assertEqual(run["correct"] + run["wrong"] + run["failed"], 8)
                self.assertLessEqual(
                    run["calls"],
                    8 * (1 + int(condition == "retry")) + int(not row["manual"]),
                )
        self.assertEqual(len(signatures), 48)

    def test_study_identity(self):
        from unittest.mock import patch
        from genesis2 import stream
        from genesis2.isolation import Refused

        log = panel.ROOT / "plain/product-once-first.jsonl"
        sheet = panel.evidence.read_object(panel.ROOT / "product-answers.json")
        replay = stream.replay
        for key in ["digest", "driver", "identity"]:

            def substituted(*args, **kwargs):
                verified = replay(*args, **kwargs)
                if key == "identity":
                    verified.header["identity"]["image"] = "sha256:" + "f" * 64
                else:
                    verified.header[key] = "f" * 64
                return verified

            with (
                self.subTest(key=key),
                patch.object(stream, "replay", substituted),
                self.assertRaisesRegex(Refused, "study condition"),
            ):
                panel.verify(log, sheet, "once-first", False, 0)

    def test_retained_artifacts(self):
        for job, serials, passed in [
            ("product", [1, 5, 7], [1, 2, 3, 5, 7, 8]),
            ("sum", [5, 8], [4, 8]),
            ("versions", [6], []),
        ]:
            sheet = panel.evidence.read_object(panel.ROOT / (job + "-answers.json"))
            path = panel.ROOT / "retry" / (job + "-once-first.jsonl")
            row = panel.verify(path, sheet, "once-first", False, 1)[-1]
            reports = row["artifact_checks"]
            self.assertEqual([t["serial"] for t in reports], serials)
            self.assertEqual(len({t["sha256"] for t in reports}), 1)
            for tool in reports:
                self.assertEqual(tool["correct"], passed)
                self.assertEqual(tool["entry"], 100)
                self.assertEqual(len(tool["sha256"]), 64)

    def test_paired_counts(self):
        rows = panel.audit()
        for group, correct, calls, fuel, tokens, wrong, failed, automatic in [
            ("plain", 43, 200, 19189, 125689, 40, 109, 0),
            ("retry", 57, 298, 19261, 207204, 43, 92, 6),
        ]:
            for key, want in [
                ("correct", correct),
                ("calls", calls),
                ("fuel", fuel),
                ("tokens", tokens),
                ("wrong", wrong),
                ("failed", failed),
                ("automatic_correct", automatic),
            ]:
                self.assertEqual(sum(r[group][key] for r in rows), want)
        for field in ("same_first_prompt", "identical_response"):
            self.assertEqual(sum(r[field] for r in rows), 171)
        self.assertEqual(sum(r["retry"]["repaired_correct"] for r in rows), 4)
        self.assertEqual(sum(r["retry"]["repair_calls"] for r in rows), 102)
        self.assertEqual(sum(len(r["paired"]["gain"]) for r in rows), 14)
        self.assertFalse(any(r["paired"]["loss"] for r in rows))
