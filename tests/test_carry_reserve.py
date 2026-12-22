from unittest import TestCase

from research.carry_reserve import Reserve, scenario, DAY


class ReserveTests(TestCase):
    def test_compounding_and_cap(self):
        b = scenario(Reserve, .04)(33, 20)
        b.accrue(0)
        for i in range(365):
            b.accrue((i+1)*DAY)
            b.nav.append(b.cash)
        self.assertGreater(b.accrual, 59.)
        self.assertLess(b.accrual, 61.)
        self.assertLessEqual(b.deposit, .5*b.cash)
        self.assertAlmostEqual(b.cash-3000, b.accrual)

    def test_freeze(self):
        b = scenario(Reserve, .04, True)(33, 20)
        b.accrue(0)
        b.accrue(45*DAY)
        self.assertAlmostEqual(b.accrual, -30.)
        self.assertEqual(b.budget("X", None, 46*DAY, .01, 0), 0)
        b.accrue(51*DAY)
        self.assertEqual(b.accrual, -30.)
        b.accrue(52*DAY)
        self.assertGreater(b.accrual, -30.)

    def test_zero(self):
        b = Reserve(33, 20)
        b.accrue(0)
        b.accrue(DAY)
        self.assertEqual(b.cash, 3000.)
