import unittest
from types import SimpleNamespace

from research.carry_pairs import Pair
from research.carry_profit_guard import Guard, STEP


def bar(close, rate=0.):
    return SimpleNamespace(open=100., close=close, low=min(close, 100.),
                           high=max(close, 100.), rate=rate, fresh=True)


class GuardTests(unittest.TestCase):
    def book(self, phase):
        b = Guard(phase, 20)
        b.sources[0, "A", "B"] = "both"
        b.positions.append(Pair(0, "A", "B", 100., 100., .15, .15, 3000., 1., False))
        return b

    def advance(self, b, i, close, rate=0., boundary=False):
        b.replay(i*STEP, {"A": bar(close, rate), "B": bar(100.)}, (), (), {}, boundary)

    def test_take_uses_net_funding_and_delayed_fill(self):
        b = self.book("Take")
        for i, price in enumerate([102.2, 102.5, 103.]):
            self.advance(b, i, price, .002 if i == 1 else 0.)
            self.assertFalse(b.log)
        self.advance(b, 3, 100.)
        x, = b.log
        self.assertEqual(x["reason"], "protect")
        self.assertGreater(x["signal_net"], 0)
        self.assertLess(x["net"], 0)
        self.assertTrue(x["pause"])
        self.assertFalse(b.marks)

    def test_trail_uses_new_peak(self):
        b = self.book("Trail")
        for i, price in enumerate([103., 106., 105.5, 104.9]):
            self.advance(b, i, price)
            self.assertFalse(b.log)
        self.advance(b, 4, 106.)
        self.assertEqual(b.log[0]["reason"], "protect")

    def test_break_even_and_control(self):
        for mode in ("Repeat", "BreakEven"):
            b = self.book(mode)
            for i, price in enumerate([100., 103., 101., 100.]):
                self.advance(b, i, price)
                self.assertFalse(b.log)
            self.advance(b, 4, 101.)
            self.assertEqual(bool(b.log), mode == "BreakEven")

    def test_stop_and_boundary_override_scheduled_exit(self):
        for price, boundary, reason in [(94., False, "stop"), (103., True, "boundary")]:
            b = self.book("Take")
            self.advance(b, 0, 103.)
            self.advance(b, 1, price, boundary=boundary)
            self.assertEqual(b.log[0]["reason"], reason)

    def test_spot_keeps_original_exit(self):
        b = self.book("Take")
        p = b.positions[0]
        p.long = "spot:B"
        b.closing = {"B": "negative"}
        self.assertEqual(b.exit_signal(p, {}, 0, 1.), "negative")
