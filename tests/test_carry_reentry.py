import unittest
from types import SimpleNamespace

import pandas as pd

from research.carry_pairs import DAY
from research.carry_feed import STEP
from research.carry_reentry import Recovery, diagnostic


class ReentryTests(unittest.TestCase):
    def setUp(self):
        bar = SimpleNamespace(open=1., close=1., low=1., high=1., fresh=True, rate=0.)
        self.rows = dict.fromkeys(["SOL", "ETH", "BTC"], bar)
        self.t = 8*DAY

    def miss(self, phase):
        b = Recovery(phase, 20)
        b.sources[0, "SOL", "ETH"] = "solo"
        b.probe.add("SOL")
        b.replay(0, self.rows, [(1., "SOL", "ETH")], [], {}, False)
        self.assertFalse(b.positions)
        self.assertAlmostEqual(b.misses[0]["half"], 3.75)
        b.alternatives[self.t] = [(1., "SOL", "BTC")]
        return b

    def test_independent_signal(self):
        for phase, expected in [("Reentry", 7.5), ("Joint", 5.25)]:
            b = self.miss(phase)
            b.replay(self.t, self.rows, [], [], {}, False)
            p, = b.positions
            self.assertEqual(p.short, "BTC")
            self.assertTrue(p.probe)
            self.assertAlmostEqual(p.qty_l, expected)

    def test_other_leg_cooling(self):
        b = self.miss("Joint")
        b.resume["BTC"] = self.t+STEP
        b.replay(self.t, self.rows, [], [], {}, False)
        self.assertFalse(b.positions)
        self.assertEqual(b.attempts[0]["outcome"], "blocked")

    def test_cleared_recovery(self):
        b = self.miss("Joint")
        b.probe.clear()
        b.replay(self.t, self.rows, [], [], {}, False)
        self.assertFalse(b.positions)
        self.assertFalse(b.waiting)

    def test_original_priority(self):
        b = self.miss("Reentry")
        b.sources[self.t, "SOL", "ETH"] = "both"
        b.replay(self.t, self.rows, [(1., "SOL", "ETH")], [], {}, False)
        self.assertEqual(b.positions[0].short, "ETH")
        self.assertEqual(b.attempts[0]["outcome"], "blocked")

    def test_no_alternative_in_control(self):
        b = self.miss("Repeat")
        b.replay(self.t, self.rows, [], [], {}, False)
        self.assertFalse(b.positions)

    def test_proxy_only(self):
        miss = pd.DataFrame([dict(period="3Y", bp=20, start="t", long="a", short="b", half=3.75)])
        ledger = miss.assign(phase="Base", net=-1., qty_l=2., long_entry=5.)
        self.assertAlmostEqual(diagnostic(miss, ledger).proxy_net[0], -.375)
        with self.assertRaises(ValueError):
            diagnostic(miss, ledger.assign(phase="Raw"))
