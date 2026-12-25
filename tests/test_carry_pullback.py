import unittest
from itertools import permutations

import numpy as np
import pandas as pd

from research.carry_opportunity import best_legs
from research.carry_pullback import candidates
from research.carry_pullback_audit import bounds


class OpportunityTests(unittest.TestCase):
    def test_independent_leg_bound(self):
        a = np.full((2, 5), 100.)
        z = np.zeros_like(a)
        x = np.array([[105., 97., 101., 102., 104.], [94., 109., 100., 96., 101.]])
        best = best_legs(a, x, z)
        self.assertAlmostEqual(best, .05+.09+.02+.04+.06+.03+.04-.001*14.07)
        for i, j in permutations(range(5), 2):
            profit = (x[:, i]-x[:, j]-.001*(200+x[:, i]+x[:, j]))/100
            self.assertTrue((profit <= best).all())

    def test_first_settlement_excluded(self):
        price = np.full((2, 1), 100.)
        self.assertAlmostEqual(best_legs(price, price, np.array([[.5], [.01]])), .008)

    def test_gap_cannot_be_bridged(self):
        price = np.full((3, 1), 100.)
        self.assertEqual(best_legs(price, np.array([[100.], [np.nan], [250.]]),
                                   np.zeros_like(price)), 0)

    def test_compounding_and_missing_slots(self):
        g = pd.DataFrame(dict(day=[0, 0, 1, 1, 2, 2], gain=.1))
        self.assertAlmostEqual(bounds(g, 12, 3, .02)[0], 100*(1.002**6-1))
        with self.assertRaises(ValueError):
            bounds(g.iloc[:-1], 12, 3, .02)

    def test_causal_pullback(self):
        p = np.r_[np.linspace(0, .05, 49), .043, .04, .035, .04]
        h = pd.DataFrame({"A": 100*(1+p), "B": 100*(1-p)})
        v = dict(A=2e7, B=3e7)
        self.assertEqual(candidates(h, v)[0][1:], ("A", "B"))
        self.assertFalse(candidates(h.iloc[:-1], v))
        self.assertFalse(candidates(h.iloc[::-1], v))
        self.assertFalse(candidates(h, dict(A=1, B=2e7)))
