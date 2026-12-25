import unittest

import numpy as np
import pandas as pd

from research.carry_budget import Budget, STEP, fraction, shock
from research.carry_integrated import Spot


class BudgetTests(unittest.TestCase):
    def test_only_closed_bars(self):
        x = pd.DataFrame(dict(close=100., low=99., high=101.), index=np.arange(290)*STEP)
        t = 289*STEP
        x.loc[t-STEP, "low"] = 95.
        x.loc[t, "high"] = 250.
        self.assertAlmostEqual(shock(x, x, t), .06)
        self.assertTrue(np.isnan(shock(x, x, t-STEP)))
        self.assertTrue(np.isnan(shock(x.drop(STEP), x, t)))

    def test_loss_budget(self):
        self.assertAlmostEqual(fraction(.04, 20)*.084, .00075)
        self.assertLess(fraction(.01, 30), fraction(.01, 20))
        self.assertLessEqual(fraction(0., 20), .02)
        self.assertEqual(fraction(np.nan, 30), .005)

    def test_recovery_and_usage(self):
        for phase, limit in (("Trend4", .005), ("TrendRisk", fraction(.03, 20))):
            b = Budget(phase, 20)
            b.moves = {(0, "X", "Y"): .03}
            b.probe.add("Y")
            rows = dict.fromkeys(["X", "Y"], Spot(100., 100., 99., 101., True, 0.))
            b.replay(0, rows, [(1., "X", "Y")], [], {}, True)
            self.assertAlmostEqual(b.log[0]["qty_l"]*100, limit*1500)
            self.assertAlmostEqual(b.total_trend, limit)
            self.assertEqual(b.log[0]["shock"], .03)
            self.assertEqual(b.total, b.peak_used)

    def test_skip_tiny_order(self):
        b = Budget("MLRisk", 30)
        b.moves = {(0, "X", "Y"): .8}
        rows = dict.fromkeys(["X", "Y"], Spot(100., 100., 99., 101., True, 0.))
        b.replay(0, rows, [(1., "X", "Y")], [], {}, True)
        self.assertEqual(b.total, 0.)
        self.assertFalse(b.log)
