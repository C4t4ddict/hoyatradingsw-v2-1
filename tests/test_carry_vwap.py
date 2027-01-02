import unittest

import numpy as np
import pandas as pd

from research.carry_vwap import N, STEP, clears, deviations, offers, stress_ok


class VwapTests(unittest.TestCase):
    def test_true_quantity_weight_and_gaps(self):
        x = pd.DataFrame(dict(price=10., base=1., quote=10.), index=np.arange(N+1)*STEP)
        x.iloc[0] = [20, 3, 60]
        y = deviations(x)
        self.assertTrue(y.iloc[:N-1].isna().all())
        self.assertAlmostEqual(y.iloc[N-1], (10*(N-1)+60)/(N+2)/10-1)
        self.assertEqual(y.iloc[N], 0.)
        x.iloc[5, 1] = 0
        self.assertTrue(deviations(x).isna().all())
        with self.assertRaises(ValueError):
            deviations(x.drop(5*STEP))

    def test_close_to_next_open_and_no_future_use(self):
        p = pd.DataFrame({"A": [9., 10., 10.], "B": [8., 7., 7.]}, index=np.arange(3)*STEP)
        g = pd.DataFrame({"A": [.03, .02, .02], "B": [-.04, -.02, -.02]}, index=p.index)
        expected = [(2*STEP, "A", "B", .02, .02)]
        self.assertEqual(list(offers(p, g, 1)), expected)
        p.iloc[-1] = 999
        self.assertEqual(list(offers(p, g, 1)), expected)
        p.iloc[1, 0] = 8
        self.assertFalse(list(offers(p, g, 1)))

    def test_fifteen_minute_clock(self):
        p = pd.DataFrame({"A": np.arange(7)+1, "B": 10-np.arange(7)},
                         index=np.arange(7)*STEP)
        self.assertEqual([x[0] for x in offers(p, 1/p, 3)], [])
        g = pd.DataFrame({"A": 10-np.arange(7), "B": np.arange(7)-10}, index=p.index)
        self.assertEqual([x[0] for x in offers(p, g, 3)], [6*STEP])

    def test_fee_and_stress_separate(self):
        self.assertTrue(clears(.008, .02, 20))
        self.assertFalse(clears(.008, .02, 30))
        self.assertFalse(clears(.2, .007, 20))
        self.assertTrue(stress_ok(.03, 30))
        self.assertFalse(stress_ok(.078155, 30))
