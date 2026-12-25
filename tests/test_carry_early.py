import unittest

import numpy as np
import pandas as pd

from research.carry_early import score
from research.carry_early_feed import STEP, interval
from research.carry_early_replay import Early, Row, signal, legs


class EarlyTests(unittest.TestCase):
    def test_prior_days_only(self):
        v = pd.Series([1e7]*29+[3e7, 9e8])
        r = pd.Series([.1]*29+[.02, 1.])
        self.assertAlmostEqual(score(v, r)["Compression"][30], 6.)
        v[30] = np.nan
        self.assertEqual(score(v, r)["Volume"][30], 3.)
        v[0] = 0
        self.assertTrue(np.isnan(score(v, r)["Volume"][30]))

    def test_incomplete_session(self):
        x = np.column_stack([np.arange(84)*STEP, np.ones(84)])
        self.assertEqual(interval(x, 0).shape, (84, 1))
        with self.assertRaises(ValueError):
            interval(x[1:], 0)

    def test_direction(self):
        a = np.ones((84, 2))
        b = a.copy()
        a[11, 1] = 1.01
        a[12:] = 0
        self.assertAlmostEqual(signal(a, b), .01)
        self.assertEqual(legs("X", .01, "Follow3"), ("X", "BTC"))
        self.assertEqual(legs("X", .01, "Fade6"), ("BTC", "X"))

    def test_timeout_and_pause(self):
        b = Early("Follow3", 20, STEP)
        rows = dict.fromkeys(["X", "BTC"], Row(1, 1, 5, 1, 1, 0))
        for i in range(37):
            b.step(rows, [(.01, "X", "BTC")], i*STEP)
        self.assertEqual(len(b.log), 1)
        self.assertEqual(b.log[0]["reason"], "timeout")
        self.assertFalse(b.positions)
        self.assertEqual(b.resume["BTC"], (36+72*12)*STEP)
