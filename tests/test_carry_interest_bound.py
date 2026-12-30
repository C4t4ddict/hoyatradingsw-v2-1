import unittest

import numpy as np
import pandas as pd

from research.carry_interest_bound import BEGIN, FLOOR, HOUR, quantity, reconstruct


def metrics(delta, qty=10):
    return dict(create_time=pd.Timestamp(BEGIN+delta, unit="ms", tz="UTC"),
                symbol="BTCUSDT", sum_open_interest=qty, sum_open_interest_value=qty*100)


class InventoryBoundTests(unittest.TestCase):
    bars = np.array([[100., 105., 95., 102., 950., 0.]])

    def test_no_future_and_last_observation(self):
        f = pd.DataFrame([metrics(0, 500), metrics(-1, 20), metrics(-HOUR)])
        self.assertEqual(quantity(f, "BTC", BEGIN, self.bars), 30.)

    def test_invalid_snapshots_relax_limit(self):
        for row in (metrics(-HOUR-1), metrics(-1, 0), metrics(-1) | {"symbol": "XRPUSDT"},
                    metrics(-1) | {"sum_open_interest_value": 1.}):
            self.assertTrue(np.isinf(quantity(pd.DataFrame([row]), "BTC", BEGIN, self.bars)))

    def test_top_eight_and_relaxations(self):
        p = pd.DataFrame([dict(opening=.001, closing=.002, trade=.003,
                               payment_allowance=.0001)]*10)
        self.assertAlmostEqual(reconstruct(p), 100*(.008+.016+.03)/.984)
        self.assertAlmostEqual(reconstruct(p, 2, True), 100*(.008+.016+.062)/.984)
        with self.assertRaises(ValueError):
            reconstruct(p.assign(closing=.125))

    def test_required_capital_from_disjoint_windows(self):
        self.assertAlmostEqual(FLOOR/(3000*1.05**360), 1.)
