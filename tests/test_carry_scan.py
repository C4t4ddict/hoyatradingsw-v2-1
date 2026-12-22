import unittest
from unittest.mock import patch

from research.carry_monitor import collect, make_row
from research.carry_scan import Scan, score, DAY, STEP
from tests.test_carry_rank import bar


def good(**changes):
    return bar(**dict(dict(latest=.0001, positive=1., v1=.0003, vol=.03,
                           v7=.003, v14=.005), **changes))


class ScannerTest(unittest.TestCase):
    def test_any_bar_and_fresh_prices(self):
        b = Scan(35)
        b.step(STEP, {"NEW": good()})
        self.assertIn("NEW", b.positions)
        with self.assertRaises(ValueError):
            b.step(STEP, {"NEW": good()})
        with self.assertRaises(ValueError):
            b.step(2*STEP, {})

    def test_gates(self):
        for change in (dict(vol=.11), dict(fresh=False), dict(v1=0), dict(fo=101.),
                       dict(liquid=False), dict(v30=float("nan")), dict(positive=.5)):
            self.assertIsNone(score(good(**change), .001))
        self.assertIsNone(score(good(), .01))

    def test_no_current_bar_information(self):
        t = 40*DAY
        rates = [dict(fundingTime=i*DAY//3, fundingRate=.0001) for i in range(26, 121)]
        spot = [[0, 100, 101, 99, 100, 0, 0, 50000] for _ in range(290)]
        perp = [x.copy() for x in spot[-2:]]
        a = make_row("T", t, spot, perp, rates, spot[-1])
        rates[-1]["fundingRate"] = -.1
        spot[-1][4] = 20
        b = make_row("T", t, spot, perp, rates, spot[-1])
        self.assertNotEqual(a.rate, b.rate)
        self.assertAlmostEqual(score(a, .001), score(b, .001))

    @patch("research.carry_monitor.live_row", side_effect=ValueError)
    def test_missing_holding(self, _):
        with self.assertRaises(RuntimeError):
            collect(0, ["A"], ["A"])
