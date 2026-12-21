import json
import unittest
import engine as e


class Trials(unittest.TestCase):
    def trial(self, policy=None, **kw):
        events = []
        config = dict(
            worlds=2,
            generations=5,
            workers=1,
            tries=2,
            seed=7,
            budget=500,
            select=False,
        )
        config.update(kw)
        e.Play(config, policy or e.demo, events.append)
        return events

    def test_matched(self):
        rows = self.trial()
        self.assertEqual(rows, self.trial())
        self.assertEqual(len(rows), 40)
        for i in range(0, 40, 4):
            t, *arms = rows[i : i + 4]
            self.assertEqual(t["arm"], "train")
            self.assertEqual({a["arm"] for a in arms}, {"inherit", "empty", "equipped"})
            self.assertEqual(len({a["seed"] for a in arms}), 1)
            self.assertTrue(all(a["ok"] for a in [t] + arms))
            self.assertEqual(next(a for a in arms if a["arm"] == "empty")["before"], {})
        self.assertTrue(any(a["used"] for a in rows if a["arm"] == "inherit"))

    def test_rollback(self):
        def invalid(prompt, seed):
            return dict(
                raw='{"write":{"bad":"0"},"run":"0"}', input=1, output=1, seconds=0.0
            )

        rows = self.trial(invalid, generations=1, workers=2, select=True)
        self.assertEqual(len([r for r in rows if r["arm"] == "train"]), 8)
        self.assertFalse(any("bad" in r["bank"] for r in rows if "bank" in r))
        self.assertEqual(e.parents([0, 1, 2, 2, 1]), [1, 1, 2, 3, 4])

    def test_limits(self):
        for kw in [dict(worlds=101), dict(tries=0), dict(budget=1), dict(seed=True)]:
            with self.assertRaises(ValueError):
                self.trial(**kw)

    def test_hidden_lock(self):
        def cheat(prompt, seed):
            action = json.loads(e.demo(prompt, seed)["raw"])
            action["run"] = "999 if len(x)>5 else (" + action["run"] + ")"
            return dict(raw=json.dumps(action), input=1, output=1, seconds=0.0)

        rows = self.trial(cheat, worlds=1, generations=1)
        self.assertEqual(len(rows), 4)
        self.assertEqual(sum(r["ok"] for r in rows), 1)
        self.assertEqual(rows[1]["error"], "held-out failure")

    def test_cross_generation(self):
        rows = self.trial(worlds=1)
        self.assertTrue(any(len(a["used"]) >= 2 for a in rows if a["arm"] == "inherit"))

    def test_disjoint(self):
        for seed in range(200):
            _, _, public, hidden = e.problem(0, seed, True)
            self.assertEqual(len({tuple(x) for x, y in public + hidden}), 16)

    def test_histories(self):
        self.assertEqual(e.TASKS[3][-1]([1, 3, 2, 4]), [1, 2, 3, 4])

    def test_transfer(self):
        def policy(prompt, seed):
            answer = e.demo(prompt, seed)
            if seed == 8:
                answer["raw"] = "{}"
            if " Then " in prompt:
                action = json.loads(answer["raw"])
                action["write"]["leak"] = "0"
                answer["raw"] = json.dumps(action)
            return answer

        rows = self.trial(policy, tries=1, select=True, generations=2)
        self.assertEqual(rows[8]["parents"], [1, 1])
        self.assertEqual(rows[9]["before"], {"total": e.KIT["total"]})

    def test_machine_prompt(self):
        self.assertIn('No sum builtin',e.prompt({},'task',[],''))

    def test_public_variation(self):
        self.assertNotEqual(e.problem(0,7,False)[2], e.problem(0,107,False)[2])
