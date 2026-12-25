from unittest import TestCase

import numpy as np

from research.carry_range_bound import DAY, HOUR, START, final_day, first_session, gain


class RangeBoundTest(TestCase):
    def test_complete_partial_day(self):
        rows = [[START+i*HOUR, 3., 2., 10.] for i in range(15)]
        self.assertEqual(final_day(rows), (150, .5))
        self.assertIsNone(final_day(rows[:-1]))
        self.assertIsNone(final_day(rows+[rows[-1]]))

    def test_short_denominator(self):
        self.assertAlmostEqual(np.exp(gain([1.], .02, 0)), 1.02*1.01)
        self.assertEqual(gain([0., .0001], .02, .001), 0.)
        with self.assertRaises(ValueError):
            gain([np.nan], .02, 0.)

    def test_boundary(self):
        self.assertEqual(first_session(0), 0)
        start = 15*HOUR
        self.assertEqual(first_session(start), DAY)
        self.assertEqual(first_session(start)+2*DAY+15*HOUR, start+3*DAY)

    def test_fee_and_size_order(self):
        x = [.04, .02, .3, .5]
        self.assertLess(gain(x, .005, .001), gain(x, .02, .001))
        self.assertLess(gain(x, .02, .001), gain(x, .02, 0.))

    def test_unique_matches_exhaustive(self):
        from itertools import combinations
        from research.carry_range_bound import distinct
        r = np.array([.001, .04, .08, .11, .13, .24, .7, 4.])
        value = np.maximum(0, r-.001*(2+r))
        best = max(np.prod([1+.02*(v if i in buy else v/(1+r[i]))
                            for i, v in enumerate(value)]) for buy in combinations(range(8), 4))
        self.assertAlmostEqual(np.exp(distinct(r, .02, .001)), best)
