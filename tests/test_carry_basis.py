import unittest

from research.carry_basis import BasisBook, premium
from research.carry_rank import HOUR, STEP
from tests.test_carry_rank import bar


class BasisTests(unittest.TestCase):
    def test_hurdle_and_open(self):
        self.assertIsNone(premium(bar(basis=.007, fo=100.1), .001))
        self.assertIsNone(premium(bar(basis=.007, fo=100.7), .0015))
        self.assertIsNone(premium(bar(basis=.007, fo=100.7, v7=-.01), .001))
        self.assertIsNone(premium(bar(basis=.001, fo=100.7), .001))

    def test_convergence(self):
        b = BasisBook(24)
        b.step(STEP, {"A": bar(basis=.008, fo=100.8, high=101)}, ())
        self.assertEqual(b.log[0]["reason"], "converged")
        self.assertAlmostEqual(b.log[0]["net"], (.8-.4008)*60/100.8)

    def test_timeout(self):
        b = BasisBook(24)
        r = bar(basis=.008, fo=100.8, f=100.8, high=101)
        b.step(0, {"A": r}, ())
        b.step(24*HOUR-STEP, {"A": r}, ())
        self.assertEqual(b.log[0]["reason"], "timeout")
        self.assertIn("A", b.probe)
