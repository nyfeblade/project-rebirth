import unittest

from genesis2 import loom, portfolio
from genesis2 import state_replay as replay


class StateReplay(unittest.TestCase):
    def test_positive_and_negative_control(self):
        # A valid Monitor / Race solver uses the stored routine for the positive control.
        code = """write(5000,[0]*5)
for i in range(len(inp)//3):
 op=inp[3*i]
 x=inp[3*i+1]+5000
 y=inp[3*i+2]
 w=5000
 a=get(w)
 for j in range(5):
  if get(5000+j)<a:
   a=get(5000+j)
 if op==0:
  put(x,get(x)+y)
 if op==1:
  if get(x)<y:
   put(x,0)
  else:
   put(x,get(x)-y)
 if op==2:
  for j in range(5):
   if get(5000+j)==a:
    put(5000+j,a+y)
 for j in range(5):
  if get(5000+j)>get(w):
   w=5000+j
 out(w-5000)"""
        action = {"program": f"save(0,{code!r})", "job": 9}
        blank = bytes(loom.SIZE)
        state, passed, stress = replay.check_loom(action, "test", blank, None)
        self.assertTrue(passed)
        self.assertEqual(stress["failures"], 0)
        dependent = {"program": "x=1", "job": 9}
        self.assertTrue(replay.check_loom(dependent, "test", state, None)[1])
        self.assertFalse(replay.check_loom(dependent, "test", blank, None)[1])

    def test_fresh_cases_within_domain(self):
        for j in range(200):
            top = int(portfolio.contract(j)[1].split("..")[1].split()[0])
            cases = list(replay.stress(j))
            self.assertEqual(set(range(1, top + 1)), {len(v) // 3 for v, _ in cases})
            for v, _ in cases:
                self.assertTrue(
                    all(0 <= x < (3, 5, 10)[i % 3] for i, x in enumerate(v))
                )
