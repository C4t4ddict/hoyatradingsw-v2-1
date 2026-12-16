import unittest
from compound_sizing import account, plan


class Sizing(unittest.TestCase):
    def test_compound(self):
        s = dict(side=1, close=100, mid=101, regime="range", atr=.2)
        for lev in [3, 4, 5]:
            for cash in [800, 1000, 1100]:
                p = plan(s, 100, cash, cash, lev)
                self.assertLessEqual(p["margin"], .2*cash)
                self.assertAlmostEqual(p["qty"]*.5, cash*.0025)
        self.assertIsNone(plan(s, 101, 1000, 1000, 3))
        with self.assertRaises(ValueError):
            plan(s, 100, 1000, 1000, 6)

    def test_limits(self):
        state = {}
        self.assertTrue(account(state, 1000, 0))
        self.assertFalse(account(state, 990, 100))
        state["losses"] = 3
        self.assertFalse(account(state, 1000, 200))
        self.assertFalse(account(state, 940, 86400000))
