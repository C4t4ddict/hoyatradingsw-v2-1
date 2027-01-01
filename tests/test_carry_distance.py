from types import SimpleNamespace
import unittest

import numpy as np
import pandas as pd

from research.carry_distance import DAY, N, STEP, Distance, nearest, schedule, triggers


class DistanceTests(unittest.TestCase):
    def test_scale_invariant_and_missing_excluded(self):
        x = np.linspace(1., 2., N)
        prices = np.column_stack((x, x*8, x[::-1], x))
        prices[0, 3] = np.nan
        pairs = list(nearest(prices))
        self.assertEqual(len(pairs), 3)
        self.assertEqual(pairs[0][:3], (0, 1, 0.))
        self.assertEqual(pairs[0][-1], .01)

    def test_no_retrace_after_reversal_or_missing(self):
        z = np.array([0., .03, -.02, 0., -.03, np.nan, .05, 0., -.04, -.02])
        self.assertEqual(list(triggers(z, .02)),
                         [(1, "Cross"), (4, "Cross"), (8, "Cross"), (9, "Retrace")])

    def test_signal_at_next_open_and_prefix_invariance(self):
        x = pd.DataFrame(1., index=np.arange(2*N)*STEP, columns=["A", "B"])
        x.iloc[N:N+2, 0] = [1.03, 1.02]
        signals, ranks = schedule(x, DAY, 2*DAY)
        self.assertEqual(signals[DAY+STEP, "Cross"][0][1:], ("B", "A"))
        self.assertEqual(signals[DAY+2*STEP, "Retrace"][0][1:], ("B", "A"))
        x.iloc[N+2:, 0] = 2.
        more, later = schedule(x, DAY, 2*DAY)
        self.assertEqual(ranks, later)
        self.assertEqual(signals, {k: v for k, v in more.items() if k[0] <= DAY+2*STEP})

    def test_worst_includes_both_mark_extremes_and_cost(self):
        row = SimpleNamespace(open=100., close=100., low=95., high=105., rate=0., fresh=True)
        book = Distance("Cross", 20, STEP)
        book.step({"A": row, "B": row}, [(.02, "A", "B")], DAY)
        self.assertAlmostEqual(book.positions[0].worst, -.104*.0035)
        self.assertEqual(book.positions[0].qty_s, .105)
