import unittest
from research.execution_cost import Costs, advance_bar
from research.scale_out import start


def position(side=1):
    return start(dict(side=side,entry=100,regime="up"),"BTC","T10",1000,0)


class ExecutionTest(unittest.TestCase):
    def test_rates(self):
        rates = dict(makerCommissionRate="0.0002",takerCommissionRate=".0005")
        fees = Costs.from_rates(rates,5)
        self.assertEqual(fees,Costs())
        self.assertAlmostEqual(fees.settle(position(),100)["cost"],.30)
        self.assertAlmostEqual(fees.settle(position(),100,True)["cost"],.10)
        with self.assertRaises(ValueError):
            Costs(slip=float("nan"))

    def test_short_funding(self):
        p = position(-1)
        p["fund"] = -.001
        self.assertAlmostEqual(Costs().settle(p,100)["pnl"],-.05)

    def test_protection_first(self):
        for shock,low,reason in [(True,103.94,"shock"),(False,100,"trail"),(False,103.94,"maker")]:
            p = position()
            p.update(floor_roi=10,peak_roi=10,pending=104)
            bar = [1,[[1,103.95,104.01,low,104]],None,shock,0]
            self.assertEqual(advance_bar(p,bar,Costs(),passive=True)["reason"],reason)

    def test_next_interval_only(self):
        p = position()
        bar = [1,[[1,104,104.01,103.94,103.96]],None,False,0]
        self.assertIsNone(advance_bar(p,bar,Costs(),passive=True))
        self.assertGreater(p["pending"],103.96)
