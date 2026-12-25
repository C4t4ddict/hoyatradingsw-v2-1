from types import SimpleNamespace
from unittest import TestCase

import numpy as np
import pandas as pd

from research.carry_liquidity import BLOCK, LOOKBACK, WEEK, feature, groups, offers
from research.carry_liquidity_audit import matched


class LiquidityTest(TestCase):
    def test_windows(self):
        h = pd.DataFrame(dict(open=100., close=100.+np.arange(LOOKBACK+1)%2,
                              volume=50000., fresh=True))
        h.loc[WEEK+1:LOOKBACK-1, "volume"] = 1e8
        h.loc[LOOKBACK-1, "close"] = 104.
        h.loc[LOOKBACK, ["open", "close", "volume"]] = 0.
        f = feature(h)
        self.assertEqual(list(f.index), [LOOKBACK])
        self.assertAlmostEqual(f.iloc[0].impact, np.log(1.01)*20)
        self.assertAlmostEqual(f.iloc[0].change, .04)
        self.assertEqual(LOOKBACK-WEEK-1, BLOCK)
        h.loc[1, "fresh"] = False
        self.assertTrue(feature(h).empty)

    def test_groups(self):
        data = {i: SimpleNamespace(impact=i) for i in range(9)}
        self.assertEqual(groups(data), {"High": [0, 1, 2, 3], "Low": [5, 6, 7, 8]})
        self.assertFalse(groups(dict(list(data.items())[:7])))

    def test_priority_and_reversal(self):
        data = {k: SimpleNamespace(change=v, sigma=s) for k, v, s in (
            ("A", -.04, .01), ("B", .05, .02), ("C", .04, .03),
            ("D", .001, .01), ("E", -.008, .02))}
        follow = offers(data, data, False)
        self.assertEqual(len(follow), 4)
        self.assertEqual(max(follow)[1:], ("D", "A"))
        self.assertEqual(max(offers(data, data, True))[1:], ("A", "D"))

    def test_matched_normalizes_size(self):
        j = pd.DataFrame(dict(phase=["LowTrend", "LowFade"], period="3Y", bp=20, start="a",
                              leader="A", hedge="B", end=["b", "c"], net=[1., -1.],
                              qty_l=[2., .5], long_entry=[50., 100.], short_entry=[100., 50.],
                              reason="timeout"))
        r = matched(j).iloc[0]
        self.assertEqual((r.bps_trend, r.bps_fade), (100., -200.))
        self.assertFalse(r.same_exit)

    def test_signed_influence(self):
        from research.carry_liquidity_review import influence
        r = influence(pd.DataFrame(dict(net=[-7., 3., 5., 1., 2.])))
        self.assertEqual((r["net"], r["without_one"], r["without_three"]), (4., -1., -6.))
