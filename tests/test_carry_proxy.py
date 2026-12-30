import unittest
from types import SimpleNamespace

import numpy as np
import pandas as pd

from research.carry_pairs import Pair
from research.carry_proxy import N, STEP, Proxy, choose, rankings


class ProxyTests(unittest.TestCase):
    def test_prior_window(self):
        f = pd.DataFrame(dict(open=100., close=100+np.sin(np.arange(N+1))*.1,
                              fresh=True, volume=50000.), index=np.arange(N+1)*STEP)
        g = f.copy()
        g.loc[N*STEP, "close"] = 200.
        scores = rankings({"BTC": f, "ETH": g})
        self.assertTrue(pd.isna(scores.loc[(N-1)*STEP, "ETH"]))
        self.assertAlmostEqual(scores.loc[N*STEP, "ETH"], 0.)
        self.assertTrue(pd.isna(scores.loc[(N+1)*STEP, "ETH"]))  # correlation collapses
        g.loc[0, "fresh"] = False
        self.assertTrue(pd.isna(rankings({"BTC": f, "ETH": g}).loc[N*STEP, "ETH"]))
        with self.assertRaises(ValueError):
            rankings({"BTC": f, "ETH": g.drop(STEP)})

    def test_threshold(self):
        row = {"B": 50., "A": 50., "SOL": 1., "C": float("nan")}
        self.assertEqual(choose(row, "SOL", 51), ("A", 50))
        self.assertEqual(choose(row, "SOL", 50), (None, 50))
        self.assertEqual(choose({"A": 51}, "SOL", 60), (None, 51))

    def book(self):
        b = Proxy("FixedGateProxy", 20)
        b.positions.append(Pair(0, "spot:BTC", "BTC", 100, 100, .5, .5, 3000, 1, False))
        b.sources[STEP, "SOL", "BTC"] = "gate"
        b.picks[STEP, "SOL", "BTC"] = ("ETH", 25, 50)
        return b

    def tick(self, b):
        rows = {c: SimpleNamespace(open=100., close=100., low=100., high=100.,
                                   fresh=True, rate=0.) for c in ("BTC", "spot:BTC", "SOL", "ETH")}
        b.replay(STEP, rows, [(1e-12, "SOL", "BTC")], [], {}, False)

    def test_hold_and_probe(self):
        b = self.book()
        b.probe.add("ETH")
        self.tick(b)
        spot, p = b.positions
        self.assertEqual(spot.long, "spot:BTC")
        self.assertEqual((p.long, p.short), ("SOL", "ETH"))
        self.assertAlmostEqual(p.price_l*p.qty_l, 5.25)
        self.assertEqual(b.reviews[0]["outcome"], "fill")

    def test_cooldown(self):
        b = self.book()
        b.resume["ETH"] = 2*STEP
        self.tick(b)
        self.assertEqual(len(b.positions), 1)
        self.assertEqual(b.reviews[0]["outcome"], "blocked")

    def test_no_bypass(self):
        b = self.book()
        b.positions.clear()
        b.resume["BTC"] = 2*STEP
        self.tick(b)
        self.assertFalse(b.positions)
        self.assertFalse(b.reviews)
