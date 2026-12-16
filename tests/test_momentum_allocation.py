import unittest
import numpy as np
from momentum_allocation import Momentum, parity
from paper_engine import DEFAULT_BASE_WEIGHTS, FOUR_HOURS_MS


def bars(n=1200):
    return {k: [[i*FOUR_HOURS_MS, 100+i, 101+i, 99+i, 100+i, 10] for i in range(n)]
            for k in DEFAULT_BASE_WEIGHTS}


class Allocation(unittest.TestCase):
    def test_contributions(self):
        c = np.array([[.25,.02],[.02,1.]])
        w = parity(c)
        np.testing.assert_allclose(w*(c@w), [.12, .12], atol=.01)

    def test_no_future(self):
        h = bars()
        m = Momentum()
        d = m.evaluate(h, 1200*FOUR_HOURS_MS)
        self.assertAlmostEqual(sum(d.target_weights.values())+d.cash_weight, 1)
        with self.assertRaises(ValueError):
            m.evaluate(h, 1199*FOUR_HOURS_MS)
