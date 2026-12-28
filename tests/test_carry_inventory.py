import unittest

import numpy as np

from research.carry_inventory import bounds, certificate


class InventoryTest(unittest.TestCase):
    def test_funding_on_prior_inventory_only(self):
        x = np.array([[100, 100, 100, 100, 0, 2]], dtype=float)
        cap, start, end = bounds(x, 100, True)
        self.assertAlmostEqual(start, .0215)
        self.assertAlmostEqual(cap+end, 0.)
        self.assertEqual(bounds(x, 0, False), (0., 0., 0.))

    def test_round_trip_and_open_positions(self):
        rng = np.random.default_rng(62)
        for _ in range(200):
            p = rng.uniform(80, 130, 8)
            f = rng.normal(0, 1, 8)
            pos = rng.uniform(-1, 1, 9)
            trade = np.diff(pos)
            x = np.column_stack([p, p+2, p-2, p, abs(trade)*p, f])
            cap, a, b = bounds(x, 100, True)
            gain = pos[-1]*p[-1]-pos[0]*100-trade@p-pos[:-1]@f
            self.assertLessEqual(gain, cap+a*abs(pos[0])*100+b*abs(pos[-1])*p[-1]+1e-9)

    def test_cap_and_missing(self):
        x = certificate([(1, .1, .2)]*10, 1000)
        self.assertAlmostEqual(x["opening"], 8*.02475*.1)
        self.assertAlmostEqual(x["closing"], 8*.02475*.2)
        with self.assertRaises(ValueError):
            bounds(np.full((2, 6), np.nan), 0., False)
