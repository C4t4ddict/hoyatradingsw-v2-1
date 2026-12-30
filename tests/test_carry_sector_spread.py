import unittest
from types import SimpleNamespace

import pandas as pd

from research.carry_sector_spread import BLOCK, STEP, Rotation, regroup, schedule, signals


class RotationTest(unittest.TestCase):
    def setUp(self):
        self.moves = dict(ETH=.02, SOL=.02, ADA=.03, DOGE=0., **{"1000PEPE": 0.})
        self.past = dict.fromkeys(self.moves, 1e7)
        self.past["SOL"] *= 2
        self.now = self.past.copy()

    def test_strict_share_and_rank(self):
        base = signals(self.moves, self.past, self.now)
        self.assertNotIn("SectorShare", base)
        self.assertEqual(base["Sector"][0], [(.02, "SOL", "1000PEPE"), (.02, "ADA", "DOGE")])
        self.now["ETH"] *= 10
        self.assertEqual(signals(self.moves, self.past, self.now)["SectorShare"][0], base["Sector"][0])

    def test_short_and_eligibility(self):
        self.moves["DOGE"] = self.moves["1000PEPE"] = .1
        self.now["DOGE"] *= 2
        self.assertEqual(signals(self.moves, self.past, self.now)["SectorShare"][0][0][1:],
                         ("1000PEPE", "SOL"))
        self.past["DOGE"] -= 1
        self.assertFalse(signals(self.moves, self.past, self.now))

    def test_control(self):
        a, b = regroup([set("ABE"), set("CD")])
        self.assertEqual(a, set("ACE"))
        self.assertEqual(b, set("BD"))

    def test_no_lookahead(self):
        frames = {}
        for coin, move in self.moves.items():
            f = pd.DataFrame(dict(open=100., close=100., fresh=True, volume=50000.),
                             index=range(0, 8*BLOCK, STEP))
            f.loc[7*BLOCK-STEP, "close"] *= 1+move
            frames[coin] = f
        before = schedule({c: f.iloc[:-48] for c, f in frames.items()})[7*BLOCK]
        self.assertIn("Sector", before)
        frames["SOL"].loc[7*BLOCK, "open"] = 1.
        self.assertEqual(schedule(frames)[7*BLOCK], before)
        frames["DOGE"].loc[0, "fresh"] = False
        self.assertFalse(schedule(frames)[7*BLOCK])

    def test_duration(self):
        b = Rotation("Sector", 20, STEP)
        p = SimpleNamespace(start=0)
        self.assertFalse(b.exit_signal(p, {}, BLOCK-2*STEP, 0))
        self.assertEqual(b.exit_signal(p, {}, BLOCK-STEP, 0), "timeout")
