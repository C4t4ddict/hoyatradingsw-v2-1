import unittest
from range_signal import signal, BAR


def candles(prices):
    return [[i*BAR, p, p+.1, p-.1, p, 1] for i, p in enumerate(prices)]


class Signal(unittest.TestCase):
    def test_range_and_shock(self):
        for sign in (1, -1):
            bars = candles([99.9, 100.1]*47 + [100-sign, 100-.7*sign])
            self.assertEqual(signal(bars, 96*BAR)["side"], sign)
            bars[-1][2] += 3
            self.assertEqual(signal(bars, 96*BAR)["regime"], "shock")

    def test_trend_and_stale(self):
        for slope, trend in ((.03, "up"), (-.03, "down")):
            bars = candles([100+i*slope for i in range(96)])
            self.assertEqual(signal(bars, 96*BAR)["regime"], trend)
            with self.assertRaises(ValueError):
                signal(bars, 97*BAR)
