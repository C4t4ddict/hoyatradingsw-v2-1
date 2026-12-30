from types import SimpleNamespace
import unittest

from research.carry_discount_cycle import Discount, STEP


def step(b, i, price, closing="", initial=False):
    def row(close):
        return SimpleNamespace(open=100., close=close, low=min(100., close),
                               high=max(100., close), fresh=True, rate=0.)
    rows = {"X": row(price), "spot:X": row(100.)}
    ticket = SimpleNamespace(coin="X", limit=100., amount=50., hedge=100., high=100.,
                             offset=.0002, outcome="filled")
    b.replay(i*STEP, rows, [], [ticket] if initial else [],
             {"X": closing} if closing else {}, False)


class DiscountTests(unittest.TestCase):
    def test_wait_for_later_confirmation_and_pay_both_fees(self):
        b = Discount("Cycle", 20)
        step(b, 0, 99., initial=True)
        self.assertFalse(b.log)
        step(b, 1, 99.)
        self.assertEqual(b.log[0]["reason"], "discount")
        step(b, 2, 100.)
        self.assertFalse(b.positions)
        step(b, 3, 100., "boundary")
        self.assertTrue(b.log[1]["reopened"])
        self.assertAlmostEqual(b.log[1]["cost"], .2)
        self.assertEqual(b.log[1]["parent"], b.log[0]["start"])

    def test_two_bars_and_reset(self):
        b = Discount("Confirm", 20)
        for i, x in enumerate((99., 100., 99., 99.)):
            step(b, i, x, initial=i == 0)
            self.assertFalse(b.log)
        step(b, 4, 99.)
        self.assertEqual(b.log[0]["reason"], "discount")

    def test_loss_on_delayed_close_pauses(self):
        b = Discount("Cycle", 20)
        step(b, 0, 99., initial=True)
        step(b, 1, 100.)
        step(b, 2, 100.)
        step(b, 3, 100.)
        self.assertTrue(b.log[0]["pause"])
        self.assertFalse(b.positions)
        self.assertGreater(b.resume["X"], 4*STEP)

    def test_original_close_cancels_wait(self):
        b = Discount("Cycle", 20)
        step(b, 0, 99., initial=True)
        step(b, 1, 99.)
        step(b, 2, 100., "rotate")
        self.assertFalse(b.waiting)
        step(b, 3, 100.)
        self.assertFalse(b.positions)

    def test_parent_and_risk_priority(self):
        for price, expected in [(99., "boundary"), (102., "stop")]:
            b = Discount("Exit", 20)
            step(b, 0, 99., initial=True)
            step(b, 1, price, "boundary")
            self.assertEqual(b.log[0]["reason"], expected)

    def test_high_cost_needs_larger_discount(self):
        b = Discount("Exit", 30)
        step(b, 0, 99.35, initial=True)
        step(b, 1, 99.35)
        self.assertFalse(b.log)
