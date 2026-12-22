import unittest
from unittest.mock import patch

from research.carry_adaptive import route


def quote(high=100.1, spot=100.):
    return dict(status="ready", opening=100., high=high, spot=spot, hedge=100.02,
                depth=100000., buy=3000.)


class AdaptiveTest(unittest.TestCase):
    def test_retry(self):
        with patch("research.carry_adaptive.snapshot", side_effect=[quote(100), quote()]):
            kind, spot, perp, q, pnl = route("X", 0, 60, .008, .001)
        self.assertEqual(kind, "retry")
        self.assertAlmostEqual(q*perp, 60)
        self.assertEqual(spot, 100.02)
        self.assertLess(pnl, 0)

    def test_market_hurdle(self):
        with patch("research.carry_adaptive.snapshot", return_value=quote(100)):
            self.assertIsNone(route("X", 0, 60, .0041, .001))
            self.assertEqual(route("X", 0, 60, .006, .001)[0], "taker")

    def test_cancel_on_gap(self):
        for q in (quote(100, 101), {"status": "gap"}):
            with patch("research.carry_adaptive.snapshot", return_value=q):
                self.assertIsNone(route("X", 0, 60, .02, .001))
