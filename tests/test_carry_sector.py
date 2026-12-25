from unittest import TestCase

import numpy as np
import pandas as pd

from research.carry_sector import STEP, candles, signals
from research.carry_sector_audit import diagnostics, empty_windows


class SectorTests(TestCase):
    def setUp(self):
        self.names = ["BTC", "SOL", "ETH", "BNB", "ADA", "DOGE"]
        self.x = np.random.default_rng(12).normal(0, .01, (43, 6))
        self.x[:-1, 2:5] = self.x[:-1, 1:2]
        self.x[-1] = [0, 0, .02, .03, .04, -.02]
        self.turn = np.full_like(self.x, 2e6)

    def test_leave_out(self):
        result = signals(self.names, self.x, self.turn)
        self.assertEqual(set(result["Peers"]["SOL"]["peers"].split("|")), {"ETH", "BNB", "ADA"})
        self.assertAlmostEqual(result["Peers"]["SOL"]["lead"], .03)
        self.assertNotIn("SOL", result["Surge"])
        self.x[-1, 1] = .009
        self.turn[-1, 2:5] *= 1.5
        updated = signals(self.names, self.x, self.turn)
        self.assertEqual(updated["Surge"]["SOL"]["lead"], result["Peers"]["SOL"]["lead"])
        self.assertAlmostEqual(updated["Theme"]["SOL"]["multiple"], 1.5)

    def test_missing_history(self):
        self.x[0, 0] = np.nan
        self.assertFalse(any(signals(self.names, self.x, self.turn).values()))

    def test_partial_candle(self):
        h = pd.DataFrame(dict(open=1., close=2., volume=5., fresh=True), index=np.arange(49)*STEP)
        data = candles(h)
        self.assertEqual(data.iloc[0].turn, 240)
        self.assertTrue(data.iloc[1].isna().all())

    def test_clipped_cooldown(self):
        j = pd.DataFrame([dict(period="91D", phase="Peers", bp=20, pause=True,
                               start="2026-12-16 08:00", end="2026-12-16 20:00", long="SOL", net=-1.)])
        self.assertEqual(diagnostics(j).iloc[0].cooldown_hours, 4.)

    def test_flat_window_boundaries(self):
        g = pd.DataFrame(dict(start=["2026-01-01", "2026-01-05"],
                              end=["2026-01-02", "2026-01-06"]))
        self.assertEqual(empty_windows(g, pd.Timestamp("2026-01-06"), 5), 1)
