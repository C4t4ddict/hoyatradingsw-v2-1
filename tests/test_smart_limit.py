import unittest
from research.smart_limit import simulate, distance
from research.scale_out import replay


def sample():
    order = dict(entry=99.98,side=1,regime="up")
    return [[i*900000,[[i*900000,100,100.1,99.95,100]],order,False,0.] for i in range(18)]


class SmartTest(unittest.TestCase):
    def test_same_baseline(self):
        bars = sample()
        bars[-1][1][0][3] = 96
        result = simulate("BTC",bars)
        self.assertAlmostEqual(result["curve"][-1],replay("BTC",bars,"T10")["curve"][-1])
        self.assertEqual(result["trades"][0]["reason"],"stop")

    def test_depth_and_fraction(self):
        self.assertFalse(simulate("BTC",sample(),depth=5)["trades"])
        self.assertAlmostEqual(simulate("BTC",sample(),fraction=.5)["curve"][-1]-1000,
                               (simulate("BTC",sample())["curve"][-1]-1000)/2)
        with self.assertRaises(ValueError):
            simulate("BTC",sample(),fraction=2)

    def test_book(self):
        bars = sample()
        self.assertEqual(distance(bars,1),3)
        self.assertIsNone(distance(bars,1,(1,100,100.01,1,100),1))
        self.assertIsNone(distance(bars,1,(2,100,100.01,1,1),1))
        self.assertGreater(distance(bars,1,(1,100,100.01,1,1),1),3)
        self.assertFalse(simulate("BTC",bars,offset=None,books={})["orders"])

    def test_no_lookahead(self):
        bars = sample()
        bars[15][1][0][3] = 80
        self.assertEqual(simulate("BTC",bars,offset=None)["trades"][0]["offset_bp"],3)
