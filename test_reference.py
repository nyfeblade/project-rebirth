import json
from unittest.mock import patch

from genesis2 import experiments, interactive, reports, schedule
from genesis2.evidence import Writer
from genesis2.isolation import Refused
from genesis2.world import World
from test_reports import Cases
from test_experiments import LOCK, MODEL, Policy
import test_interactive


class Versions(Cases):
    def test_neutral_reference(self):
        stage = self.mission["steps"][0] | dict(expected=[9182792])
        original = schedule.prompt(World(), stage, "", version=1)
        sequence = schedule.prompt(World(), stage, "", version=2)
        diagnosis = schedule.prompt(World(), stage, "", version=3)
        self.assertNotIn("(out 19)", original)
        self.assertIn("(do (out 19) (out 4))", sequence)
        self.assertEqual(sequence, diagnosis)
        self.assertNotIn("9182792", diagnosis)
        for v in [0, 4, True, 1.0, "1"]:
            with self.assertRaises(Refused):
                schedule.prompt(World(), stage, "", version=v)

    def test_public_correction(self):
        seen = []

        def ask(task, seed):
            seen.append(task)
            return dict(raw='{"program":"(out (unknown 3))"}')

        m = schedule.open_goal("Pick your own method.", [])
        for version in [1, 2, 3]:
            seen.clear()
            schedule.play(self.cfg, m, ask, lambda _: None, version=version)
            self.assertEqual("At byte 6" in seen[1], version == 3)
            self.assertNotIn("unknown", seen[2])

    def test_distinct_versions(self):
        paths = []
        with patch.object(experiments, "Broker", Policy):
            for v in (1, 2, 3):
                path = self.base / str(v)
                paths.append(path)
                experiments.run(
                    path, None, LOCK, MODEL, self.cfg, self.mission, version=v
                )
                self.assertEqual(reports.summarize(path)["prompt_version"], v)
        with self.assertRaises(Refused):
            reports.compare(paths)

    def test_version_tampering(self):
        self.run_fake()
        data = [
            json.loads(line)["event"] for line in self.log.read_bytes().splitlines()
        ][:-1]
        for v in (None, False, 1.0, 44):
            dst = self.base / str(v)
            with Writer(dst) as out:
                out.put(data[0] | dict(prompt_version=v))
                for event in data[1:]:
                    out.put(event)
                out.commit()
            with self.assertRaises(Refused):
                experiments.replay(dst)

    def test_tool_version(self):
        script = test_interactive.Interactive()
        script.setUp()
        self.addCleanup(script.doCleanups)
        fp = interactive.run(
            self.log, None, LOCK, MODEL, version=3, **test_interactive.CONF
        )
        result = interactive.replay(self.log)
        self.assertEqual(fp, result.digest)
        self.assertEqual(result.header["prompt_version"], 3)
        self.assertIn("(out 19)", script.provider.ask.call_args_list[0].args[0])
        self.assertIn("division by zero", script.provider.ask.call_args_list[2].args[0])
