import unittest

from research.carry_hybrid import Hybrid, HOUR, STEP
from tests.test_carry_rank import bar


def rebound(**kw):
    return bar(mean=102., z=-2.2, turn=.003, **kw)


class HybridTests(unittest.TestCase):
    def test_spot_only(self):
        b = Hybrid(25)
        b.step(0, {"A": rebound(), "B": rebound()}, ())
        self.assertEqual(len(b.positions), 1)
        b.step(STEP, {"B": rebound(s=103., high=500., rate=.5)}, ())
        trade = b.log[0]
        self.assertEqual(trade["reason"], "mean_target")
        self.assertEqual(trade["funding"], 0)
        self.assertEqual(trade["perp_open"], 0)
        self.assertAlmostEqual(trade["net"], .15*(3-.203))

    def test_carry_priority(self):
        b = Hybrid(25)
        b.step(HOUR, {**{str(i): rebound() for i in range(4)}, "A": rebound(v30=.001)}, ())
        self.assertTrue(all(p.kind == "carry" for p in b.positions.values()))
        self.assertEqual(len(b.positions), 4)

    def test_stop_and_timeout(self):
        for s, reason in [(99., "stop"), (100., "timeout")]:
            b = Hybrid(25)
            b.step(0, {"A": rebound()}, ())
            b.step(6*HOUR-STEP, {"A": rebound(s=s)}, ())
            self.assertEqual(b.log[0]["reason"], reason)
            self.assertIn("A", b.pause)

    def test_no_chase(self):
        b = Hybrid(25)
        b.step(0, {"A": rebound(so=101.9)}, ())
        self.assertFalse(b.positions)
