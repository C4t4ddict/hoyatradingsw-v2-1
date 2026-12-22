import unittest
from unittest.mock import patch

from research.carry_maker import Maker, quote, HOUR
from tests.test_carry_limit import market
from tests.test_carry_scan import good


def book(**kw):
    b = Maker()
    b.market = lambda c, t: market(spot=100., **kw)
    return b


class MakerTests(unittest.TestCase):
    def test_volatility_and_maker(self):
        self.assertEqual(quote(.01), .0002)
        self.assertEqual(quote(.09), .0008)
        b = book()
        b.step(0, {"A": good(rate=.1)}, {"A"})
        x = b.log[0]
        self.assertAlmostEqual(x["perp_open"], 100.03)
        self.assertAlmostEqual(x["cost"], x["qty"]*(.001*300.08+.0002*100.03))
        self.assertEqual(x["funding"], 0)
        self.assertLess(x["worst_pct"], 0)

    def test_no_backfill(self):
        b = book(high=100.03)
        rows = {c: good() for c in "ABCDE"}
        b.step(0, rows)
        self.assertEqual(len(b.orders), 4)
        self.assertFalse(b.positions)
        self.assertEqual(b.cooldown["E"], HOUR)

    def test_switch_miss(self):
        b = book(buy=1.)
        switch = {"incoming": "A"}
        b.pending = switch
        b.step(0, {"A": good()})
        self.assertEqual(switch["status"], "cancelled")
        self.assertFalse(b.positions)

    def test_no_future_resize(self):
        for hedge in (99, 101):
            b = book(hedge=hedge)
            b.step(0, {"A": good()})
            self.assertAlmostEqual(b.positions["A"].qty if b.positions else b.log[0]["qty"], 58.8/100.03)
        with self.assertRaises(ArithmeticError):
            book(hedge=104).step(0, {"A": good()})

    @patch("research.carry_maker.snapshot", return_value={"status": "missing"})
    def test_missing_archive(self, _):
        with self.assertRaises(FileNotFoundError):
            Maker().step(0, {"A": good()})
