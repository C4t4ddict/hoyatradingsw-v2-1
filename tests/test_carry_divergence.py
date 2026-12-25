import unittest
from types import SimpleNamespace

import numpy as np
import pandas as pd

from research.carry_divergence import crossings, Divergence, HOUR, STEP


def history():
    t = np.arange(121)
    log = .08*np.sin(t/8)
    x = pd.DataFrame({"A": np.exp(log+.003*np.sin(t)), "B": np.exp(log)})
    x.loc[120, "B"] *= 1.05
    return x


def bar(close=100):
    return SimpleNamespace(open=100, close=close, high=max(close, 100), low=min(100, close),
                           fresh=True, rate=0.)


class DivergenceTests(unittest.TestCase):
    def test_reference_excludes_jump(self):
        x = history()
        self.assertEqual(crossings(x)[0][1:], ("A", "B"))
        self.assertEqual(crossings(x.iloc[:-1]), [])
        x.loc[119, "B"] *= 1.05
        self.assertFalse(crossings(x))

    def test_invalid_or_dislocated(self):
        for bad in (0., np.nan, 9999.):
            x = history()
            x.loc[120, "A"] = bad
            self.assertFalse(crossings(x))

    def test_recovery_both_legs(self):
        b = Divergence("reverse", 20, STEP)
        signals = [(1., "A", "B")]
        b.step({"A": bar(94), "B": bar()}, signals, 0)
        self.assertEqual(b.log[0]["reason"], "stop")
        for coin in ("A", "B"):
            self.assertEqual(b.resume[coin], STEP+72*HOUR)
        rows = {"A": bar(), "B": bar()}
        b.enter(rows, signals, 72*HOUR)
        self.assertFalse(b.positions)
        b.enter(rows, signals, STEP+72*HOUR)
        p = b.positions[0]
        self.assertAlmostEqual(p.qty_l*p.price_l, .0025*p.before)
        self.assertAlmostEqual(p.qty_s*p.price_s, .0025*p.before)

    def test_timeout_and_fees(self):
        b = Divergence("follow", 20, STEP)
        for t in range(0, 24*HOUR, STEP):
            b.step({"A": bar(), "B": bar()}, [(1., "B", "A")], t)
        self.assertEqual(b.log[0]["reason"], "timeout")
        self.assertAlmostEqual(b.log[0]["cost"], .06)


class AuditTests(unittest.TestCase):
    def test_invalid_cost(self):
        from research.carry_divergence_audit import verify
        b = Divergence("reverse", 20, STEP)
        b.step({"A": bar(94), "B": bar()}, [(1., "A", "B")], 0)
        g = pd.DataFrame(b.log)
        s = SimpleNamespace(bp=20, cost=g.cost.sum(), net=g.net.sum(), trades=1, stops=1)
        verify(g, s)
        with self.assertRaises(AssertionError):
            verify(g.assign(cost=0), s)
