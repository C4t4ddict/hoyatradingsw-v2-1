import unittest

from research.multi_compound import blocked, portfolio


def series(coin,filled=True):
    order = dict(entry=100,side=1,regime="up",net_bps=20 if coin=="SOL" else 10)
    return [[0,[[0,101,102,99.9 if filled else 100.1,101]],order,False,0],
            [900000,[[900000,101,102,96,100]],None,False,0]]


class PortfolioTest(unittest.TestCase):
    def test_rank_and_risk(self):
        feeds = {k:series(k) for k in ("BTC","SOL")}
        curve,trades,orders,reason = portfolio(feeds)
        self.assertEqual(trades[0]["coin"],"SOL")
        self.assertEqual(reason["warmup"],1)
        self.assertEqual(orders,1)
        self.assertAlmostEqual(curve[-1],2995.5)

    def test_no_retroactive_fill(self):
        _,trades,orders,_ = portfolio(dict(BTC=series("BTC"),SOL=series("SOL",False)))
        self.assertEqual(orders,1)
        self.assertFalse(trades)

    def test_cap_and_correlation(self):
        p = dict(coin="BTC",side=1,margin=50,loss=3)
        q = dict(p,coin="SOL")
        returns = dict(BTC=list(range(96)),SOL=list(range(96)))
        self.assertEqual(blocked(p,[q],1000,returns),"correlated")
        self.assertEqual(blocked(p,[dict(q,loss=10)],1000,returns),"risk")
        self.assertEqual(blocked(p,[dict(q,margin=170)],1000,returns),"margin")
        self.assertIsNone(blocked(p,[dict(q,side=-1)],1000,returns))

    def test_alignment(self):
        broken = series("SOL")
        broken[-1][0] += 1
        with self.assertRaises(ValueError):
            portfolio(dict(BTC=series("BTC"),SOL=broken))
