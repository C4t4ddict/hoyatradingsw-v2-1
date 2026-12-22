import unittest

import numpy as np
import pandas as pd

from research.carry_relative import HOUR, STEP, Relative, rank
from tests.test_carry_venues import data


class RelativeTests(unittest.TestCase):
    def test_signal(self):
        t = np.arange(169)
        common = np.sin(t)*.01
        close = pd.DataFrame({"A": np.exp(common+t*.0004), "B": np.exp(common)})
        costs = {"A": 0., "B": 0.}
        self.assertEqual(rank(close, costs, 20)[0][1:], ("A", "B"))
        self.assertFalse(rank(close[:-1], costs, 20))
        self.assertFalse(rank(close, {"A": .1, "B": 0.}, 20))
        close.iloc[4, 0] = np.nan
        self.assertFalse(rank(close, costs, 20))

    def test_dollars_and_funding(self):
        b = Relative(28, 20, STEP)
        rows = {"A": data(open=50, close=50, high=51, low=49, rate=.001), "B": data()}
        b.step(rows, [(.04, "A", "B")], 0)
        p = b.positions[0]
        self.assertAlmostEqual(p.qty_l*p.price_l, p.qty_s*p.price_s)
        b.step(rows, [], 72*HOUR-STEP)
        self.assertEqual(b.log[0]["reason"], "timeout")
        self.assertAlmostEqual(b.log[0]["funding"], -.015)
        self.assertAlmostEqual(b.cash, 2999.925)

    def test_stop_and_take_profit(self):
        for price, reason in [(94, "stop"), (110, "target")]:
            b = Relative(28, 20, STEP)
            b.step({"A": data(close=price, high=111, low=93), "B": data()}, [(.1, "A", "B")], 0)
            self.assertEqual(b.log[0]["reason"], reason)

    def test_halt_does_not_reset(self):
        b = Relative(28, 20, STEP)
        b.peak = 3100
        b.step({}, [], 0)
        b.cash = 3200
        b.step({"A": data(), "B": data()}, [(.1, "A", "B")], STEP)
        self.assertFalse(b.positions)
