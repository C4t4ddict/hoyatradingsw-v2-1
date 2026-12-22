import unittest
from unittest.mock import patch

from research.carry_cycle import Cycle, decision
from research.carry_rank import Position, STEP, HOUR
from tests.test_carry_rank import bar


def row(**kw):
    return bar(**dict(dict(rate=.001, latest=.001, v1=.001, settled=True), **kw))


class CycleTests(unittest.TestCase):
    def book(self):
        b = Cycle(34, 20)
        b.positions["A"] = Position("A", "maker", 0, 100., 100., .6, 3000., False, .01)
        return b

    def test_no_double_credit(self):
        b = self.book()
        b.step(0, {"A": row()}, ())
        self.assertFalse(b.settlements)
        b.step(STEP, {"A": row()}, ())
        b.step(2*STEP, {"A": row()}, {"A"})
        self.assertAlmostEqual(sum(x["amount"] for x in b.settlements), .12)
        self.assertAlmostEqual(b.log[0]["funding"], .12)
        self.assertAlmostEqual(b.cash, 3000+.12-.192)

    def test_cut_then_exit(self):
        b = self.book()
        b.step(STEP, {"A": row(rate=-.0001, v1=0.)}, ())
        self.assertEqual(b.settlements[-1]["action"], "partial")
        self.assertAlmostEqual(b.positions["A"].qty, .3)
        b.step(2*STEP, {"A": row(rate=-.0001, latest=-.0001, v1=0.)}, ())
        self.assertIn("A", b.probe)
        self.assertAlmostEqual(sum(x["amount"] for x in b.settlements),
                               sum(x["funding"] for x in b.log))

    def test_sizing_only(self):
        b = self.book()
        b.positions["A"].funding = 2.
        with patch("research.carry_reserve.Dynamic.enter", side_effect=lambda *args:
                   self.assertAlmostEqual(b.cash, 3001.2)):
            b.enter(HOUR, {})
        self.assertEqual(b.cash, 3000.)
        self.assertEqual(decision(row(v7=-.001)), "rotate")
