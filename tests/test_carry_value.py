import unittest

from research.carry_value import ValueRotation, horizon
from tests.test_carry_scan import good
from tests.test_carry_limit import market


class ValueTests(unittest.TestCase):
    def setUp(self):
        self.b = ValueRotation()
        self.b.market = lambda c, t: market(spot=100)
        self.rows = {"A": good(v1=.002)}
        self.b.step(0, self.rows)
        self.rows["B"] = good(v30=.04, v14=.02, v7=.012, v1=.003)

    def compare(self):
        return self.b.compare([(.01, "A")], [(.04, "B")], self.rows)

    def test_cash_flows(self):
        gain, _, _, edge, keep, details = self.compare()
        self.assertEqual(details["days"], 14)
        self.assertAlmostEqual(gain, edge-keep-details["close_cost"]-.001*details["new_amount"])
        self.assertGreater(gain, 0)
        self.b.probe.add("B")
        probe = self.compare()
        self.assertAlmostEqual(probe[-1]["new_amount"], details["new_amount"]/2)
        self.assertLess(probe[0], gain)

    def test_order_by_dollars(self):
        self.rows["C"] = good(v30=.035, v14=.019, v7=.01, v1=.002)
        self.b.probe.add("B")
        result = self.b.compare([(.01, "A")], [(.04, "B"), (.03, "C")], self.rows)
        self.assertEqual(result[2], "C")

    def test_weak_funding_and_capacity(self):
        self.assertEqual(horizon(good(v1=0)), 7)
        self.rows["B"] = good()
        self.assertLess(self.compare()[0], 0)
        self.b.cash = 20
        self.assertIsNone(self.compare())
