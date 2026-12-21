import unittest

from research.multi_compound import portfolio
from research.risk_target import choose, score


class RiskTargetTest(unittest.TestCase):
    def test_cap_and_size(self):
        order = dict(side=1,entry=100,regime="up")
        bars = dict(BTC=[[0,[[0,100,101,99.9,100]],order,False,0]])
        for risk in (.0005,.001,.0015):
            p = portfolio(bars,risk=risk)[1][0]
            self.assertAlmostEqual(p["margin"]*p["loss"]/100,3000*risk)
        for risk in (0,.0016,float("nan")):
            with self.assertRaises(ValueError):
                portfolio(bars,risk=risk)

    def test_quarter_choice(self):
        self.assertEqual(choose({}),("Hour10",[]))
        past = dict(Hour=[3000]*288+[2850],Pattern=[3000]*288+[3150])
        winner,rows = choose(past)
        self.assertEqual(winner,"Pattern")
        self.assertEqual(rows[1]["hits"],1)
        self.assertEqual(len(rows),2)

    def test_drawdown_and_tail_penalty(self):
        equal = dict(ret=2,dd=1,worst=-1,hit_pct=0,negative_pct=50)
        self.assertGreater(score(equal),score(dict(equal,worst=-2)))
        self.assertGreater(score(equal),score(dict(equal,dd=2)))
