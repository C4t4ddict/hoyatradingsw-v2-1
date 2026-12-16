import unittest
from range_signal import BAR
from compound_sizing import account, plan


class Sizing(unittest.TestCase):
    def test_compound(self):
        s = dict(side=1, close=100, mid=101, regime="range", atr=.2)
        s.update(bar=0, entry_funding=0., history=[
            [(j-96)*BAR, 100, max(100, s["mid"]), min(100, s["mid"]), s["mid"], 1]
            for j in range(96)])
        for lev in [3, 4, 5]:
            for cash in [800, 1000, 1100]:
                p = plan(s, 100, cash, cash, lev)
                self.assertLessEqual(p["margin"], .2*cash)
                self.assertAlmostEqual(p["qty"]*.5, cash*.0025)
        self.assertIsNone(plan(s, 101, 1000, 1000, 3))
        with self.assertRaises(ValueError):
            plan(s, 100, 1000, 1000, 6)

    def test_limits(self):
        state = {}
        self.assertTrue(account(state, 1000, 0))
        self.assertFalse(account(state, 990, 100))
        state["losses"] = 3
        self.assertFalse(account(state, 1000, 200))
        self.assertFalse(account(state, 940, 86400000))


class NetExpectancy(unittest.TestCase):
    def example(self, side, move=.35):
        end = 100 + side*move
        return dict(side=side, bar=0, close=100, mid=100+side, regime="range",
                    atr=.2, entry_funding=0., history=[
                        [(j-96)*BAR, 100, max(100, end), min(100, end), end, 1]
                        for j in range(96)])

    def test_timeout_net_funding_and_threshold(self):
        for side in (1, -1):
            s = self.example(side)
            def order(**updates):
                return plan(dict(s, **updates), 100, 1000, 1000, 3)
            net = 35 - 10*(2+side*.0035)
            self.assertAlmostEqual(order()["net_bps"], net)
            self.assertIsNone(order(min_net_bps=16))
            self.assertIsNone(order(entry_funding=side*.0006))
            self.assertAlmostEqual(order(entry_funding=-side*.0006)["net_bps"], net)
            self.assertLess(order(entry_funding=side*.0002)["qty"], order()["qty"])
            self.assertIsNone(plan(self.example(side, .25), 100, 1000, 1000, 3))

    def test_invalid_or_future_input(self):
        s = self.example(1)
        for rate in [None, float("nan"), float("inf")]:
            self.assertIsNone(plan(dict(s, entry_funding=rate), 100, 1000, 1000, 3))
        for limit in [0, -1, float("nan")]:
            with self.assertRaises(ValueError):
                plan(dict(s, min_net_bps=limit), 100, 1000, 1000, 3)
        s["history"][-1][0] = 0
        self.assertIsNone(plan(s, 100, 1000, 1000, 3))

    def test_stop_before_target(self):
        s = self.example(1)
        for row in s["history"]:
            row[2:4] = [102, 99]
        metrics = {}
        self.assertIsNone(plan(s, 100, 1000, 1000, 3, metrics=metrics))
        self.assertAlmostEqual(metrics["net_bps"], -49.97)
