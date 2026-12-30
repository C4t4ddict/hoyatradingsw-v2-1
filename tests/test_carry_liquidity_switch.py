import unittest
from types import SimpleNamespace

from research.carry_liquidity_switch import Shared, choose, groups, history, rank


class LiquiditySwitchTests(unittest.TestCase):
    def test_fallback_and_inverse(self):
        for band, primary, other in [("High", "Trend", "Fade"), ("Low", "Fade", "Trend")]:
            self.assertEqual(choose("Adaptive", band, [1]*9, [2]*10), primary)
            self.assertEqual(choose("Switch", band, [], []), primary)
            self.assertEqual(choose("Inverse", band, [], []), other)

    def test_cost_gate_and_outlier(self):
        self.assertEqual(choose("Adaptive", "High", [-1]*10, [0]*10), "Skip")
        self.assertEqual(choose("Adaptive", "High", [-50]*9+[9999], [1]*10), "Fade")
        self.assertEqual(choose("Adaptive", "Low", [1]*10, [1]*10), "Trend")

    def test_only_closed_in_band_and_window(self):
        log = [dict(end=t, band=b, net=i, qty_l=1, long_entry=100)
               for i, (t, b) in enumerate([("01", "High"), ("02", "High"),
                                            ("03", "Low"), ("04", "High"), ("05", "High")])]
        self.assertEqual(history(log, "High", "02", "04"), [300., 100.])

    def test_combined_order_and_direction(self):
        data = {c: SimpleNamespace(change=x, sigma=.01, impact=i)
                for i, (c, x) in enumerate(zip("ABCDEFGH", [.04, 0, .005, 0, -.08, 0, 0, 0]))}
        bands = groups(data)
        candidates = rank(data, bands)
        b = Shared("Switch", 20)
        orders = b.prepare(data, bands, candidates, {"High": "Trend", "Low": "Fade"})
        self.assertEqual(orders[0][1:], ("E", "F"))
        self.assertEqual(orders[3][1:], ("A", "B"))
        rows = {c: SimpleNamespace(open=1.) for c in data}
        b.enter(rows, orders, 0)
        self.assertEqual(len(b.positions), 2)
        self.assertEqual(b.entries["E", "F"]["side"], "Fade")
        self.assertEqual(b.entries["A", "B"]["side"], "Trend")

    def test_previous_signal_prices_only(self):
        import numpy as np
        import pandas as pd
        from research.carry_liquidity import LOOKBACK, feature
        h = pd.DataFrame(dict(close=100+np.arange(LOOKBACK+1)%3, volume=100000.,
                              open=100., fresh=True))
        before = feature(h).iloc[-1]
        h.loc[LOOKBACK] = [10000., 0., 500., False]
        pd.testing.assert_series_equal(before, feature(h).iloc[-1])
