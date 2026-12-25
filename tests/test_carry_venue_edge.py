import unittest
from types import SimpleNamespace

import pandas as pd

from research.carry_venue_edge import Dual, HOUR, envelope, offer, reconcile


def row(price, spread=0., gap7=0.):
    return SimpleNamespace(open=price, close=price, low=price, high=price, rate=0.,
                           fresh=True, spread=spread, gap7=gap7)


class DualTests(unittest.TestCase):
    def test_cost_and_direction(self):
        a = row(100, .003, .002)
        self.assertIsNone(offer("BTC", a, "Spread", 20))
        self.assertIsNone(offer("BTC", a, "Combined", 30))
        self.assertEqual(offer("BTC", a, "Combined", 20)[1:], ("BY-BTC", "BN-BTC"))
        self.assertEqual(offer("BTC", row(100, -.005), "Spread", 20)[1:], ("BN-BTC", "BY-BTC"))
        self.assertIsNone(offer("BTC", row(100, -.005, .004), "Combined", 20))

    def test_margin_and_pause(self):
        b = Dual("Raw", 20)
        rows = {"BN-X": row(101, .01), "BY-X": row(100)}
        orders = [offer("X", rows["BN-X"], "Raw", 20)]
        b.step(rows, orders, 0)
        p = b.positions[0]
        self.assertEqual(p.qty_l, p.qty_s)
        self.assertAlmostEqual(p.qty_s*101, 60.)
        rows["BN-X"].spread = 0
        b.step(rows, [], HOUR)
        self.assertAlmostEqual(sum(b.wallet.values()), b.cash)
        self.assertLess(b.cash, 3000.)
        rows["BN-X"].spread = .01
        b.step(rows, orders, 73*HOUR)
        self.assertFalse(b.positions)
        b.step(rows, orders, 74*HOUR)
        self.assertTrue(b.positions[0].probe)
        self.assertAlmostEqual(b.positions[0].qty_s*101, b.cash*.01)

    def test_no_cross_wallet_borrowing(self):
        b = Dual("Raw", 20)
        b.wallet["BY"] = 1.
        with self.assertRaises(ArithmeticError):
            b.step({"BN-X": row(101), "BY-X": row(100)}, [(.01, "BY-X", "BN-X")], 0)

    def test_bound_and_empty(self):
        x = pd.DataFrame(dict(open=[100., 100.], close=[100., 100.], rate=[.01, .01]))
        y = x.copy()
        y.rate = 0.
        self.assertEqual(envelope(x, y).iloc[0], 0.)
        self.assertAlmostEqual(envelope(x, y).iloc[1], .02475*.01)
        reconcile(pd.DataFrame(), SimpleNamespace(trades=0, ret=0, cost=0, dd=0, stops=0), 0)
