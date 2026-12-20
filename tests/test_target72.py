import unittest
from research.target72 import measure, Results
from research.market72 import variant
from research.multi_compound import portfolio


class TargetTest(unittest.TestCase):
    def test_windows_and_cross_boundary(self):
        s = measure([100.]*288+[105.]*289)
        self.assertEqual((s["windows"],s["blocks"],s["hits"],s["block_hits"]),(289,2,288,1))
        self.assertAlmostEqual(s["best"],5.)
        with self.assertRaises(ValueError):
            measure([1]*288)

    def test_chain(self):
        r = Results()
        r.append("test","X",0,[3000.],[])
        with self.assertRaises(ValueError):
            r.append("test","X",1800000,[3000.],[])

    def test_dynamic_and_filter(self):
        order = dict(entry=100,side=-1,regime="down",aligned=True,rotated=False,dynamic=3.)
        bars = dict(ALT=[[0,[[0,101,101,99,100]],order,False,0]])
        self.assertIsNone(variant(bars,rotation=True)["ALT"][0][2])
        result = portfolio(variant(bars,hour=True,dynamic=True))
        self.assertEqual(result[1][0]["activation"],3.)
        self.assertNotIn("activation",order)

    def test_account_carry(self):
        state = dict(cash=2800.,peak=3000.)
        bars = dict(BTC=[[0,[[0,100,102,98,100]],dict(entry=100,side=1,regime="up"),False,0]])
        self.assertEqual(portfolio(bars,ledger=state)[2],0)
        with self.assertRaises(ValueError):
            portfolio(bars,ledger=state)
