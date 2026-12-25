from collections import namedtuple
from types import SimpleNamespace
from unittest import TestCase

import pandas as pd

from research.carry_grid import Grid, execution, feature, quote


Bar = namedtuple("Bar", "open close low high bottom top volume buy fresh rate")
A = Bar(100, 98, 97, 101, 97, 101, 10000, 4000, True, 0.)
B = Bar(100, 101, 99, 102, 99, 102, 10000, 4000, True, 0.)


class GridTest(TestCase):
    def test_frozen_signal(self):
        h = pd.DataFrame(dict(close=100., volume=50000., fresh=True), index=range(290))
        h.loc[289, "close"] = 200.
        f = feature(h)
        self.assertEqual(list(f.index), [289])
        self.assertEqual(f.iloc[0].center, 100.)

    def test_price_and_cost_floor(self):
        x = SimpleNamespace(gap=.009, vol=.001, center=100.)
        self.assertEqual(quote(x, "Grid", 20)[:3], (-1, .0064, 2))
        self.assertEqual(quote(x, "Grid", 30)[:3], (-1, .0104, 1))
        self.assertEqual(quote(x, "Fixed", 20)[:3], (-1, .008, 2))

    def test_cross_touch_and_depth(self):
        self.assertEqual(execution(A, 1, 100., 10.), "crossed")
        self.assertEqual(execution(A, -1, 101., 10.), "miss")
        self.assertEqual(execution(A, -1, 100.5, 50.), "thin")
        self.assertEqual(execution(A, 1, 99., 50.), "fill")

    def test_delayed_hedge_and_cost(self):
        g = Grid("Fixed", 20)
        x = dict(A=SimpleNamespace(gap=-.001, center=100., vol=.01),
                 B=SimpleNamespace(gap=0., center=100., vol=.01))
        g.step({"A": A, "B": B}, x, 0, ("A", "B"))
        r, = g.log
        self.assertEqual(r["short_entry"], 101.)
        self.assertAlmostEqual(r["delay_pnl"], r["gross"])
        self.assertAlmostEqual(r["cost"], 15*(.0002+.001*98/99.2+.002))
        self.assertIn("A", g.resume)

    def test_no_replacement_on_miss(self):
        g = Grid("Fixed", 20)
        x = dict(A=SimpleNamespace(gap=-.001, center=100., vol=.01),
                 B=SimpleNamespace(gap=0., center=100., vol=.01))
        g.step({"A": A._replace(bottom=99.2), "B": B}, x, 0)
        self.assertEqual(g.orders[0]["status"], "miss")
        self.assertFalse(g.positions)
        self.assertEqual(g.nav[-1], 3000.)
