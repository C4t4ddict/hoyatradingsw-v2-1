from types import SimpleNamespace
from unittest import TestCase

from research.carry_integrated import Combined, Spot, STEP, DAY


def ticket(c, outcome="filled"):
    return SimpleNamespace(coin=c, amount=58.8, limit=100., hedge=100., outcome=outcome,
                           offset=.0004, high=100.2)


def bars():
    return {k: Spot(100., 100., 99., 101., True, 0.) for c in "ABCDEFGH" for k in (c, "spot:"+c)}


class IntegratedTests(TestCase):
    def test_shared_clock_and_recovery(self):
        b = Combined("Trend4", 20)
        b.replay(0, bars(), [], [ticket("A")], {"A": "rotate"}, False)
        self.assertAlmostEqual(b.log[0]["cost"], 58.8*.0032)
        b.replay(STEP, bars(), [(1, "A", "B")], [], {}, False)
        self.assertFalse(b.positions)
        b.replay(STEP+3*DAY, bars(), [(1, "A", "B")], [], {}, False)
        p, = b.positions
        self.assertTrue(p.probe)
        self.assertAlmostEqual(p.qty_l*p.price_l, .0025*b.cash)

    def test_miss_does_not_free_same_slot(self):
        b = Combined("ML3", 20)
        b.replay(0, bars(), [], [ticket("A", "queue"), ticket("B"), ticket("C"), ticket("D")], {}, False)
        self.assertEqual([p.short for p in b.positions], ["B", "C"])
        self.assertEqual(b.decisions[-1][-1], "fill")
        self.assertIn((0, "carry", "spot:D", "D", "blocked"), b.decisions)

    def test_shared_limit_and_conflict(self):
        b = Combined("Trend4", 20)
        b.replay(0, bars(), [(1, "A", "B")], [ticket(c) for c in "ACDEF"], {}, False)
        self.assertEqual([p.short for p in b.positions], ["B", "C", "D", "E"])
        self.assertLessEqual(b.max_used, .2)

    def test_shared_halt(self):
        b = Combined("ML4", 20)
        b.peak = 3100
        b.replay(0, bars(), [(1, "A", "B")], [ticket("C")], {}, False)
        self.assertTrue(b.halted)
        self.assertFalse(b.positions)
        self.assertEqual([x["reason"] for x in b.log], ["lock", "lock"])
