import unittest
from research.walk_stress import boundary, chain, select
from research.scale_out import replay


class WalkTest(unittest.TestCase):
    def test_chain_includes_peak_from_prior_fold(self):
        result = chain([[3300,3000],[2700,3150]])
        self.assertAlmostEqual(result["ret"],5.)
        self.assertAlmostEqual(result["dd"],100*600/3300)

    def test_windows(self):
        self.assertEqual((boundary(13)-boundary(1))//86400000,1096)
        self.assertEqual(select(dict(a=dict(ret=5,dd=4),b=dict(ret=4,dd=1))),"b")

    def test_depth_filter(self):
        for side in (1,-1):
            bars = [[0,[[0,100,100.01,99.99,100]],dict(side=side,entry=100,regime="range"),False,0]]
            self.assertEqual(len(replay("BTC",bars,"T10")["trades"]),1)
            self.assertFalse(replay("BTC",bars,"T10",penetration=.0005)["trades"])
