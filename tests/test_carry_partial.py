import unittest

from research.carry_partial import Partial, cut
from research.carry_rank import Position, STEP
from tests.test_carry_rank import bar


class PartialTests(unittest.TestCase):
    def setup_book(self):
        b = Partial(30, 20)
        b.positions["A"] = Position("A", "maker", 0, 100., 100., .6, 3000., False, .01)
        return b

    def test_cash_and_funding(self):
        b = self.setup_book()
        r = bar(so=125, fo=125, s=125, f=125, high=125, rate=.001)
        b.step(STEP, {"A": r}, ())
        self.assertAlmostEqual(b.positions["A"].qty, .48)
        self.assertEqual(b.log[0]["reason"], "partial")
        b.step(2*STEP, {"A": r}, {"A"})
        self.assertAlmostEqual(sum(x["qty"] for x in b.log), .6)
        self.assertAlmostEqual(sum(x["funding"] for x in b.log), .125*(.6+.48))
        self.assertAlmostEqual(sum(x["cost"] for x in b.log), .6*(.001*350+.0002*100))
        self.assertAlmostEqual(b.cash, b.nav[-1])

    def test_risk_precedence(self):
        b = self.setup_book()
        b.step(STEP, {"A": bar(s=125, f=125, high=150)}, ())
        self.assertEqual(b.log[0]["reason"], "margin")
        self.assertFalse(b.positions)

    def test_no_dust(self):
        self.assertEqual(cut(.61, 100, 3000), 0.)
