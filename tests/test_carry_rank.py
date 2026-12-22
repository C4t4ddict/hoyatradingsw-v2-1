import unittest
from types import SimpleNamespace

from research.carry_rank import Book, HOUR, STEP, DAY


def bar(**kw):
    return SimpleNamespace(**dict(dict(v30=.01, v14=.002, v7=.001, basis=0., so=100.,
                                       fo=100., s=100., f=100., high=100., rate=0.,
                                       fresh=True, liquid=True), **kw))


class CarryTests(unittest.TestCase):
    def test_rank_cap(self):
        b = Book(23)
        b.step(HOUR, {str(i): bar(v30=.01*i) for i in range(6)}, ())
        self.assertEqual(set(b.positions), set("2345"))
        self.assertLessEqual(sum(p.qty*200 for p in b.positions.values()), 600)

    def test_funding_and_cost(self):
        b = Book(23)
        b.step(HOUR, {"A": bar(rate=.1)}, ())
        b.step(HOUR+STEP, {"A": bar(rate=.001)}, {"A"})
        self.assertAlmostEqual(b.log[0]["funding"], .06)
        self.assertAlmostEqual(b.cash, 3000-.24+.06)

    def test_recovery(self):
        b = Book(23)
        b.step(HOUR, {"A": bar(f=102., high=102.)}, ())
        self.assertEqual(b.log[-1]["reason"], "stop")
        b.step(HOUR+3*DAY, {"A": bar()}, ())
        self.assertFalse(b.positions)
        b.step(HOUR+4*DAY, {"A": bar()}, ())
        self.assertAlmostEqual(b.positions["A"].qty, b.cash*.01/100)

    def test_mark(self):
        for high, error in [(float("nan"), ValueError), (201, ArithmeticError)]:
            with self.assertRaises(error):
                Book(23).step(HOUR, {"A": bar(high=high)}, ())

    def test_sticky(self):
        b = Book(23)
        b.peak = 3100
        b.step(HOUR, {}, ())
        b.cash = 3200
        b.step(HOUR+DAY, {"A": bar()}, ())
        self.assertFalse(b.positions)

    def test_migration(self):
        from research.carry_rank import SUNSET
        b = Book(23)
        t = SUNSET["EOS"]
        b.step(t-7*HOUR, {"EOS": bar()}, ())
        b.step(t-STEP, {"EOS": bar()}, ())
        self.assertEqual(b.log[0]["reason"], "sunset")
        b.step(t+17*HOUR, {"EOS": bar()}, ())
        self.assertFalse(b.positions)

    def test_missing_history_and_fees(self):
        b = Book(23)
        b.step(HOUR, {"A": bar(v30=float("nan")), "B": bar(v30=.0039)}, ())
        self.assertFalse(b.positions)

    def test_expired_funding_and_current_settlement(self):
        import numpy as np
        import pandas as pd
        from unittest.mock import patch
        from research.carry_feed import funding, epoch
        t = epoch("2024-02")
        series = np.arange(t-31*DAY, t+8*HOUR, 8*HOUR)
        values = pd.DataFrame({"t": series, "r": [.0001]*(len(series)-1)+[.5]})
        with patch("research.carry_feed.pd.read_csv", side_effect=[values[:-1], values[-1:]]):
            x = funding("A", "2024-02", np.array([t, t+10*DAY]))
        self.assertAlmostEqual(x.v30.iloc[0], .009)
        self.assertFalse(x.fresh.iloc[-1])
        self.assertTrue(np.isnan(x.v7.iloc[-1]))
