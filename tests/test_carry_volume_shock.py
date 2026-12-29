import unittest
from types import SimpleNamespace

import pandas as pd

from research.carry_volume_shock import HOUR, STEP, Intraday, blocks, events, matched, offers


class VolumeShockTest(unittest.TestCase):
    def setUp(self):
        self.t = 291*STEP
        self.btc = pd.DataFrame(dict(open=100., close=100., volume=50000., fresh=True),
                                index=range(0, self.t, STEP))
        self.alt = self.btc.copy()
        self.alt.iloc[-3:, 2] *= 4
        self.alt.iloc[-1, 1] = 103.

    def test_prefix_and_tie(self):
        found = events(dict(BTC=self.btc, B=self.alt, A=self.alt))
        self.assertEqual(list(found), [self.t])
        self.assertEqual(found[self.t]["coin"], "A")
        self.assertEqual(found[self.t]["ratio"], 4)
        self.assertEqual(found[self.t]["group"], "Extend")
        self.alt.loc[self.t] = [100, 1, 1e9, True]
        self.assertEqual(found, events(dict(BTC=self.btc, A=self.alt)))

    def test_missing_and_threshold(self):
        self.alt.iloc[-1, 2] -= 1
        self.assertFalse(events(dict(BTC=self.btc, A=self.alt)))
        self.alt.iloc[-1, 2] += 2
        self.alt.loc[0, "fresh"] = False
        self.assertFalse(events(dict(BTC=self.btc, A=self.alt)))
        with self.assertRaises(ValueError):
            blocks(self.alt.drop(STEP))

    def test_down_retrace(self):
        self.alt.iloc[-2:, 1] = [95., 97.]
        e = events(dict(BTC=self.btc, A=self.alt))[self.t]
        self.assertFalse(offers(e, "ExtendFade"))
        self.assertEqual(offers(e, "RetraceFollow")[0][1:], ("BTC", "A"))
        self.assertEqual(offers(e, "RetraceFade")[0][1:], ("A", "BTC"))

    def test_pair_matching(self):
        e = events(dict(BTC=self.btc, A=self.alt))[self.t]
        signals = pd.DataFrame([dict(period="3Y", start=self.t, **e)])
        j = pd.DataFrame([dict(period="3Y", start=self.t, phase="Extend"+side, score=e["score"],
                               bp=20, long=l, short=s, qty_l=.1, long_entry=100, net=net)
                          for side, l, s, net in [("Follow", "A", "BTC", .1), ("Fade", "BTC", "A", -.2)]])
        self.assertTrue(matched(j.iloc[:1], signals).empty)
        self.assertEqual(matched(j, signals).iloc[0].Fade, -200)
        j.loc[0, "short"] = "A"
        with self.assertRaises(ValueError):
            matched(j, signals)

    def test_horizon(self):
        b = Intraday("ExtendFollow", 20, STEP)
        p = SimpleNamespace(start=0)
        self.assertFalse(b.exit_signal(p, {}, HOUR-2*STEP, 0))
        self.assertEqual(b.exit_signal(p, {}, HOUR-STEP, 0), "timeout")
