import tempfile
from pathlib import Path
from unittest import TestCase

import pandas as pd

from research.carry_sentiment import DAY, lagged, permitted, settled, snapshot


class SentimentTest(TestCase):
    def test_lags_and_gaps(self):
        index = {0: 35, DAY: 60, 2*DAY: 11}
        self.assertEqual(lagged(index, 3*DAY-1, "Joint"), (DAY, 60))
        self.assertEqual(lagged(index, 3*DAY-1, "Lag48"), (0, 35))
        self.assertIsNone(lagged(index, 4*DAY, "Against")[1])

    def test_direction(self):
        for up, mood in [(True, 40), (False, 60)]:
            self.assertTrue(permitted("Against", up, mood, -1))
            self.assertFalse(permitted("Joint", up, mood, -1))
            self.assertTrue(permitted("Lag48", up, mood, 0))
            self.assertTrue(permitted("WithMood", not up, mood, -1))
            self.assertFalse(permitted("WithMood", up, mood, 1))
            self.assertFalse(permitted("Against", up, None, 1))
            self.assertFalse(permitted("Joint", up, 50, 1))
        self.assertTrue(permitted("Funding", True, None, 0))

    def test_settlement_boundary(self):
        x = pd.Series([.01]+[0.]*287+[.05, 0.])
        self.assertEqual(settled(x).iloc[288], .01)
        self.assertEqual(settled(x).iloc[289], .05)

    def test_invalid_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"index.csv"
            for raw in ("0,10\n0,20", "0,101", "1,30"):
                p.write_text(raw)
                with self.assertRaises(ValueError):
                    snapshot(p)

    def test_no_phantom_candidates(self):
        from research.carry_sentiment import attach_rates
        f = pd.DataFrame(columns=["impact", "change"])
        attach_rates(f, pd.Series([.01]*300))
        self.assertTrue(f.empty)
