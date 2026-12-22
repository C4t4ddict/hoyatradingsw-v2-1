import unittest
from types import SimpleNamespace

from research.carry_pairs import HOUR
from research.carry_venues import VenueBook, opportunity


def data(**kw):
    return SimpleNamespace(**dict(dict(open=100., close=100., high=101., low=99., fresh=True,
                                       rate=0., gap7=.002, gap14=.003, gap30=.006, spread=0.), **kw))


class VenueTests(unittest.TestCase):
    def test_direction(self):
        self.assertEqual(opportunity("A", data(), .001)[1:], ("BY-A", "BN-A"))
        r = data(gap30=-.007, gap7=-.001, gap14=-.001)
        self.assertEqual(opportunity("A", r, .001)[1:], ("BN-A", "BY-A"))
        self.assertIsNone(opportunity("A", data(gap7=-.001), .001))
        self.assertIsNone(opportunity("A", data(gap30=.003), .001))

    def test_paired_settlement(self):
        b = VenueBook(27, 20, HOUR)
        rows = {"BN-A": data(rate=.002), "BY-A": data(rate=.001)}
        b.step(rows, [opportunity("A", rows["BN-A"], .001)], 0)
        b.step(rows, [], HOUR, rows)
        self.assertAlmostEqual(b.log[0]["funding"], .06)
        self.assertAlmostEqual(b.cash, 2999.82)

    def test_each_margin(self):
        for a, s in [(data(low=.1), data()), (data(), data(high=200.))]:
            with self.assertRaises(ArithmeticError):
                VenueBook(27, 20, HOUR).step({"BY-A": a, "BN-A": s}, [(.01, "BY-A", "BN-A")], 0)

    def test_reversal_and_recovery(self):
        rows = {"BN-A": data(gap14=-.001), "BY-A": data()}
        b = VenueBook(27, 20, HOUR)
        offer = [(.01, "BY-A", "BN-A")]
        b.step(rows, offer, 0)
        self.assertEqual(b.log[0]["reason"], "negative")
        b.enter(rows, offer, 72*HOUR)
        self.assertFalse(b.positions)
        b.enter(rows, offer, 73*HOUR)
        self.assertAlmostEqual(b.positions[0].qty_l, b.cash*.01/100)

    def test_no_double_use(self):
        b = VenueBook(27, 20, HOUR)
        b.enter({"A": data(), "B": data(), "C": data()}, [(.01, "A", "B"), (.02, "B", "C")], 0)
        self.assertEqual(len(b.positions), 1)
        self.assertEqual(b.positions[0].long, "B")
