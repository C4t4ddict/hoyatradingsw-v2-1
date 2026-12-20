import unittest

from research.profit72 import trigger
from research.execution_cost import Costs, advance_bar
from research.scale_out import start


class ProfitTest(unittest.TestCase):
    def test_bounds(self):
        self.assertEqual(trigger(.001),2)
        self.assertEqual(trigger(.005),4.5)
        self.assertEqual(trigger(.02),10)
        with self.assertRaises(ValueError):
            trigger(float("nan"))

    def test_baseline_and_long_short(self):
        for side in (1,-1):
            p = start(dict(entry=100,side=side,regime="up"),"BTC","T10",1000,0)
            sub = [1,100,101 if side==1 else 100,100 if side==1 else 99,100]
            bar = [1,[sub],None,False,0]
            self.assertIsNone(advance_bar(p,bar,Costs()))
            p["activation"] = 2
            trade = advance_bar(p,bar,Costs())
            self.assertEqual(trade["reason"],"trail")
            self.assertGreaterEqual(trade["roi"],2)

    def test_stop_first(self):
        p = start(dict(entry=100,side=1,regime="up"),"BTC","T10",1000,0)
        p["activation"] = 2
        bar = [1,[[1,100,103,98,100]],None,False,0]
        self.assertEqual(advance_bar(p,bar,Costs())["reason"],"stop")
