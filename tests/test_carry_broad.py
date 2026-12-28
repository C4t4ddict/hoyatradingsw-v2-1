import unittest

import numpy as np
import pandas as pd

from research.carry_broad import combine, inventory_cap


class BroadTests(unittest.TestCase):
    def test_fixed_holding_includes_funding_and_initial_fee(self):
        p = np.array([100., 101., 102., 110.])
        cap = inventory_cap(p, p, np.array([1., 0., 0., 1.]), np.array([0., .2, .3, 0.]), p, 1, 3)
        self.assertAlmostEqual(cap, 1.65)

    def test_random_partial_windows_with_closed_month(self):
        rng = np.random.default_rng(63)
        for _ in range(300):
            p = rng.uniform(2, 20, 10)
            q = np.r_[0., rng.normal(size=9), 0.]
            f = rng.normal(size=10)
            trades = np.diff(q)
            prices = p+rng.uniform(-1., 1., 10)
            a, b = sorted(rng.choice(11, 2, replace=False))
            pnl = q[b]*p[b-1]-q[a]*p[a-1]-trades[a:b]@prices[a:b]-q[a:b]@f[a:b]
            cap = inventory_cap(p-1, p+1, abs(trades), f, p, a, b)
            self.assertLessEqual(pnl, cap+1e-9)

    def test_participation_threshold(self):
        core = pd.DataFrame(dict(opening=.01, closing=0., floor=1000., turnover_gain=30.), index=range(29))
        extra = pd.DataFrame(dict(august_day=range(1, 30), cap=100.))
        result = combine(core, extra)
        np.testing.assert_allclose(result.needed_pct, 10.)
        np.testing.assert_allclose(result.upper_10, 5.)

    def test_only_month_boundaries_remove_core_inventory(self):
        core = pd.DataFrame(dict(opening=.01, closing=.02, floor=1000., turnover_gain=0.), index=range(29))
        extra = pd.DataFrame(dict(august_day=range(1, 30), cap=10.))
        result = combine(core, extra)
        self.assertAlmostEqual(result.monthly_flat_100.iloc[0], (1.01/.98-1)*100)
        self.assertAlmostEqual(result.monthly_flat_100.iloc[-1], 2.)
        np.testing.assert_allclose(result.monthly_flat_100[1:-1], result.upper_100[1:-1])
