import unittest
from types import SimpleNamespace

import pandas as pd

from research.carry_attribution import Account, DAY, attribute, ms, split


class AttributionTests(unittest.TestCase):
    def setUp(self):
        self.t = "2025-01-01 09:00"
        self.plan = pd.DataFrame([dict(period="3Y", bp=20, start=self.t, long="SOL",
                                       short="BTC", agreed=False)])
        self.scores = self.plan.assign(Raw=15., anchor=ms(self.t),
                                       last_label=ms(self.t)-4*DAY, samples=100)

    def test_forecast_execution_separation(self):
        self.assertEqual(split(self.plan, self.scores).group.iloc[0], "positive_unfilled")
        self.assertEqual(split(self.plan, self.scores.assign(Raw=0.)).group.iloc[0], "nonpositive")
        self.assertEqual(split(self.plan, self.scores.assign(Raw=float("nan"))).group.iloc[0], "cold")
        self.plan["agreed"] = True
        self.assertEqual(split(self.plan, self.scores).group.iloc[0], "both")
        with self.assertRaises(ValueError):
            split(self.plan, self.scores.assign(Raw=-1.))

    def test_embargo(self):
        for scores in (self.scores.assign(samples=99), self.scores.assign(anchor=ms(self.t)+1),
                       self.scores.assign(last_label=ms(self.t)-3*DAY)):
            with self.assertRaises(ValueError):
                split(self.plan, scores)

    def test_interaction(self):
        frame = pd.DataFrame([dict(bp=20, phase=k, ret=v) for k, v in
                              dict(Carry=1, Both=3, Solo=2, Repeat=6, Score=9).items()])
        row = attribute(frame, "ret", ["bp"]).iloc[0]
        self.assertEqual((row.both_pp, row.solo_pp), (3., 2.))

    def test_half_below_minimum(self):
        b = Account("Solo", 20)
        b.sources[0, "SOL", "BTC"] = "solo"
        b.probe.add("SOL")
        rows = dict.fromkeys(["SOL", "BTC"], SimpleNamespace(open=1.))
        b.enter(rows, ([(1., "SOL", "BTC")], []), 0)
        self.assertFalse(b.positions)
        self.assertEqual(b.small[0]["half"], 3.75)
        self.assertIn("SOL", b.probe)

    def test_prior_block_not_counted(self):
        b = Account("Solo", 20)
        b.probe.add("SOL")
        b.resume["SOL"] = 3*DAY
        b.enter({}, ([(1., "SOL", "BTC")], []), 0)
        self.assertFalse(b.small)
