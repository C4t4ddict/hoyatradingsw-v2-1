import unittest

import numpy as np
import pandas as pd

from research.carry_lead_lag import Response, SPAN, STEP, events, offers


def prices(shock):
    ret = np.r_[np.tile([.001, -.001], 144), shock]
    return pd.DataFrame(dict(open=1., close=1+ret, fresh=True, volume=50000.),
                        index=np.arange(len(ret))*STEP)


class LeadLagTests(unittest.TestCase):
    def test_beta_precedes_shock_and_entry_follows_close(self):
        f = {"BTC": prices(.02), "X": prices(.002)}
        schedule = events(f, "BTC")
        self.assertEqual(list(schedule), [289*STEP])
        hit = schedule[289*STEP]
        self.assertAlmostEqual(hit["beta"], 1.)
        self.assertAlmostEqual(hit["score"], .018)
        for df in f.values():
            df.loc[289*STEP] = [1., .5, True, 50000.]
        self.assertAlmostEqual(events(f, "BTC")[289*STEP]["score"], .018)

    def test_tie_break_exclusions_and_both_directions(self):
        f = {"ETH": prices(-.01), "BTC": prices(0), "Z": prices(-.002),
             "A": prices(-.002), "B": prices(.01)}
        hit = events(f, "ETH")[289*STEP]
        self.assertEqual(offers(hit, "ETHLag")[0][1:], ("ETH", "A"))
        self.assertEqual(offers(hit, "ETHOpposite")[0][1:], ("A", "ETH"))
        hit["move"] = .01
        self.assertEqual(offers(hit, "ETHLag")[0][1:], ("A", "ETH"))

    def test_missing_and_thin_history(self):
        for col, value in [("fresh", False), ("volume", 1.)]:
            x = prices(.001)
            x.loc[:, col] = value
            self.assertFalse(events({"BTC": prices(.01), "X": x}, "BTC"))
        with self.assertRaises(ValueError):
            events({"BTC": prices(.01), "X": prices(.001).drop(STEP)}, "BTC")

    def test_no_gap_or_weak_leader(self):
        for x, y in [(.003, 0.), (.01, .009)]:
            self.assertFalse(events({"BTC": prices(x), "A": prices(y)}, "BTC"))

    def test_timeout(self):
        b = Response("BTCLag", 20, STEP)
        p = type("Position", (), {"start": STEP})()
        self.assertFalse(b.exit_signal(p, {}, SPAN-STEP, 0.))
        self.assertEqual(b.exit_signal(p, {}, SPAN, 0.), "timeout")
