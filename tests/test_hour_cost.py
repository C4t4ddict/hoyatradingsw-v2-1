import unittest
from research.execution_cost import Costs
from research.hour_cost import fees, fixed_limit


class HourCostTest(unittest.TestCase):
    def test_rates(self):
        self.assertEqual(fees(12),Costs())
        self.assertEqual(fees(0),Costs(0,0,0))
        with self.assertRaises(ValueError):
            fees(-1)

    def test_limit_keeps_funding(self):
        trade = dict(gross=8,funding=2,entry_fee=2,exit_fee=5,slip=5)
        self.assertEqual(fixed_limit([trade])["limit_bp"],6)
        self.assertFalse(fixed_limit([dict(trade,gross=1)])["feasible"])
        with self.assertRaises(ValueError):
            fixed_limit([])
