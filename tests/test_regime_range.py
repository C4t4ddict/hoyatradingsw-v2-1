import unittest

from research.regime_range import reversal, separate
from research.smart_limit import simulate


class RangeTest(unittest.TestCase):
    def test_symmetric_reversal_and_cost(self):
        for side in (1,-1):
            closes = [99.9,100.1]*47+[100-1.5*side,100-side]
            signal = reversal(closes,closes[-1])
            self.assertEqual(signal["side"],side)
            self.assertTrue(2<=signal["range_target"]<=5)
            self.assertIsNone(reversal(closes[:-1]+[100-.2*side],100-.2*side))

    def test_target_and_stop_priority(self):
        order = dict(entry=99.98,side=1,regime="range",range_target=2.5)
        for low,reason in [(99.95,"target"),(97,"stop")]:
            sub = [[0,100,100,99.95,100],[1,100,102,low,101]]
            run = simulate("BTC",[[0,sub,order,False,0]])
            self.assertEqual(run["trades"][0]["reason"],reason)
            self.assertAlmostEqual(run["trades"][0]["roi"],2.5 if reason=="target" else -2)

    def test_shock(self):
        order = dict(side=1,regime="up")
        bars = [[0,[[0,100,101,99,100]],order,True,0]]
        self.assertIsNone(separate(bars)[0][2])
