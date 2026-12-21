"""A call returning and a world retaining useful work are different observations."""

from pathlib import Path
from unittest import TestCase
from genesis2 import assessment, evidence, reports, stream_score, machine

ROOT = Path(__file__).parent / "examples"


def counts(attempted=0, returned=0, faulted=0, unresolved=0, inherited_faults=0):
    return dict(
        attempted=attempted,
        returned=returned,
        faulted=faulted,
        unresolved=unresolved,
        inherited_faults=inherited_faults,
    )


class VMCalls(TestCase):
    def test_faults_in_series(self):
        path = ROOT / "versions/memory/753-1-0"
        result = assessment.assess(
            path, evidence.read_object(path.with_name(path.name + "-rubric.json"))
        )
        totals = result["totals"]
        self.assertEqual(totals["prior_calls"], 0)
        self.assertEqual(totals["vm_calls"], counts(2, 0, 2, 0, 2))
        self.assertEqual(totals["vm_calls"], result["jobs"][2]["vm_calls"])
        summary = reports.summarize(path / "003.jsonl", path / "002.jsonl")
        self.assertEqual(summary["arms"]["open"]["vm_calls"], totals["vm_calls"])

    def test_working_stream(self):
        root = ROOT / "streams"
        path = root / "journals/claude-guided.jsonl"
        result = stream_score.score(
            path, evidence.read_object(root / "guided-answers.json")
        )["runs"][0]
        self.assertEqual(result["totals"]["prior_calls"], 10)
        self.assertEqual(result["totals"]["vm_calls"], counts(12, 12))
        self.assertEqual(result["blocks"][0]["vm_calls"], counts(6, 6))
        self.assertEqual(result["requests"][0]["vm_calls"], counts(1, 1))
        self.assertEqual(
            reports.summarize(path)["arms"]["open"]["vm_calls"], counts(12, 12)
        )

    def test_nested(self):
        from genesis2.vm_calls import observe

        def observed(expression, memory=None):
            return observe(machine.execute(expression, [], memory)["calls"])

        memory = machine.execute("(do (store 0 (call 100)) (store 100 (out 9)))")[
            "memory"
        ]
        self.assertEqual(observed("(do (call 0) (in 1))", memory), counts(2, 2))
        self.assertEqual(
            observed("(do (put 106 0) (call 0))", memory), counts(2, 0, 2, 0, 1)
        )
        self.assertEqual(observed("(call 1)"), counts(1, 0, 1, 1))
        self.assertEqual(observed("(call 65535)"), counts(1, 0, 1, 1))
        self.assertEqual(observed("(out 2)"), counts())

    def test_cli(self):
        from io import StringIO
        from contextlib import redirect_stdout
        from genesis2 import assessment_cli, offline

        path = ROOT / "versions/memory/753-1-0"
        for show, data in [
            (
                assessment_cli.display,
                assessment.assess(
                    path,
                    evidence.read_object(path.with_name(path.name + "-rubric.json")),
                ),
            ),
            (
                offline.display,
                reports.summarize(path / "003.jsonl", path / "002.jsonl"),
            ),
        ]:
            text = StringIO()
            with redirect_stdout(text):
                show(data)
            self.assertIn("2 VM calls", text.getvalue())
            self.assertIn("2 faulted", text.getvalue())
            self.assertIn("2 on inherited source", text.getvalue())
