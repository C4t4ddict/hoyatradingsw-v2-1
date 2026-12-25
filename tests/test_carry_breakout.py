from types import SimpleNamespace
from unittest import TestCase

import pandas as pd

from research.carry_breakout import feature, orders
from research.carry_breakout_audit import excluded


def bars():
    h = pd.DataFrame(dict(open=100., close=100., volume=50000., fresh=True), index=range(304))
    h.loc[288:299, "volume"] *= 2
    h.loc[299:302, "close"] = 101.
    return h


class BreakoutTest(TestCase):
    def test_causal_windows(self):
        h = bars()
        h.loc[288, "close"] = 105.
        h.loc[300, "volume"] = 900000.
        h.loc[303, ["volume", "open", "close"]] = 1
        f = feature(h)
        self.assertEqual(list(f.index), [303])
        r = f.iloc[0]
        self.assertAlmostEqual(r.delta, .01)
        self.assertEqual(r.multiple, 2.)
        self.assertTrue(r.hold)
        self.assertFalse(r.back)
        h.loc[0, "fresh"] = False
        self.assertTrue(feature(h).empty)

    def test_reentry_and_rebreak(self):
        h = bars()
        h.loc[300, "close"] = 100.
        r = feature(h).iloc[-1]
        self.assertFalse(r.hold or r.back)
        h.loc[299:301, "close"] = 99.
        h.loc[302, "close"] = 100.
        r = feature(h).iloc[-1]
        self.assertAlmostEqual(r.delta, -.01)
        self.assertTrue(r.back)

    def test_rank_and_reverse(self):
        data = dict(A=SimpleNamespace(delta=-.02, multiple=1, hold=False, back=True),
                    B=SimpleNamespace(delta=.01, multiple=2, hold=True, back=False),
                    C=SimpleNamespace(delta=0, move=.003), D=SimpleNamespace(delta=0, move=.001))
        self.assertEqual(max(orders(data, "Base"))[1:], ("D", "A"))
        self.assertEqual(max(orders(data, "Both"))[1:], ("B", "D"))
        self.assertEqual(max(orders(data, "Fade"))[1:], ("A", "D"))

    def test_exclusion_is_on_base_path(self):
        x = pd.DataFrame(dict(period="3Y", phase="Base", bp=20, multiple=[1, 2, 3],
                              delta=.01, hold=[True, False, True], back=False, net=[1., -2., 3.]))
        r = excluded(x).iloc[-1]
        self.assertEqual((r.removed, r.missed, r.avoided, r.net), (2, 1, 2, -1))
