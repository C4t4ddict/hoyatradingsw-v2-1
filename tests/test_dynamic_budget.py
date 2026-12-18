import unittest
from research.dynamic_budget import adjust


class BudgetTest(unittest.TestCase):
    def test_recovery(self):
        state = {}
        for i, factor in enumerate([1., .7, .7, .95, .95, 1.]):
            adjust(state, i, 3000, [dict(pnl=-1 if i<2 else 1)])
            self.assertAlmostEqual(state["factor"], factor)
        self.assertEqual(len(state["changes"]), 3)

    def test_drawdown_latch(self):
        state = {}
        for nav, factor in [(2940,.5),(2910,.25),(2850,0),(3000,0)]:
            adjust(state, 0, nav, [dict(pnl=1)]*2)
            self.assertEqual(state["factor"], factor)
