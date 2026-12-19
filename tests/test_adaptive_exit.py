import unittest
from research.adaptive_exit import configure, early_exit
from research.execution_cost import Costs, advance_bar
from research.scale_out import start


class ExitTest(unittest.TestCase):
    def setUp(self):
        self.p = start(dict(entry=100,side=1,regime="up"),"BTC","T10",1000,0)
        self.history = [[i,[[i,100,102,98,100]]] for i in range(16)]

    def test_risk(self):
        for policy in ("swing","atr"):
            configure(self.p,self.history,policy)
            self.assertEqual(self.p["loss"],6.)
            self.assertAlmostEqual(self.p["loss"]*self.p["margin"]/100,2.5)

    def test_guard_next_bar_gap(self):
        configure(self.p,[],"steps")
        bar = [1,[[1,100,102.6,99.9,102]],None,False,0]
        self.assertIsNone(advance_bar(self.p,bar,Costs()))
        self.assertEqual(self.p["guard"],1)
        result = advance_bar(self.p,[2,[[2,99,100,98,99]],None,False,0],Costs())
        self.assertEqual((result["price"],result["reason"]),(99,"guard"))

    def test_time_and_break(self):
        configure(self.p,[],"time")
        self.assertIsNone(early_exit(self.p,self.history,86399999))
        self.assertEqual(early_exit(self.p,self.history,86400000),"timeout")
        configure(self.p,[],"break")
        self.history[-1][1][0][4] = 99
        self.assertEqual(early_exit(self.p,self.history,1),"break")
