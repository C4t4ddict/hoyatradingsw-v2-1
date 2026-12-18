import unittest
from research.path_edge import PathGate


class PathTest(unittest.TestCase):
    def test_asof(self):
        order = dict(side=1,regime="up")
        x = dict(**order,margin=100,pnl=.3,end=1,reason="trail")
        gate = PathGate([x]*12+[dict(x,end=2,pnl=-100),dict(x,reason="end",pnl=-200)])
        self.assertFalse(gate(1,order))
        self.assertTrue(gate(2,order))
        self.assertAlmostEqual(gate.log[-1]["net_bp"],10.)
        self.assertFalse(gate(3,order))
        self.assertFalse(gate(100*86400000,order))

    def test_minimum_per_side_and_regime(self):
        x = dict(side=-1,regime="down",end=1,pnl=1,margin=20,reason="trail")
        gate = PathGate([x]*12)
        self.assertFalse(gate(2,dict(x,side=1)))
        self.assertFalse(gate(2,dict(x,regime="range")))
        self.assertTrue(gate(2,x))
        self.assertFalse(PathGate([x]*11)(2,x))
