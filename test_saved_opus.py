import unittest

from genesis2 import loom
from genesis2.isolation import Refused
from genesis2.labjobs import LEDGER
from qa.opus_history import challenge


class Transfer(unittest.TestCase):
    def test_new_customers(self):
        state = loom.execute("save(1000," + repr(LEDGER) + ")", [], bytes(loom.SIZE))
        self.assertEqual(challenge(state["memory"], 2)["requests"], 396)

    def test_damaged(self):
        for broken in [
            bytes(loom.SIZE),
            loom.execute('save(1000,"out(0)")', [], bytes(loom.SIZE))["memory"],
        ]:
            with self.assertRaises(Refused):
                challenge(broken, 1)
