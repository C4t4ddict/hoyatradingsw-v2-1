import unittest
import pandas as pd
from research.timeframe72 import direction, fill


class TimeTest(unittest.TestCase):
    def test_boundary(self):
        bars = pd.DataFrame(dict(close=100.,quote=10.),index=[i*900000 for i in range(80)])
        bars.iloc[67,0] = 110
        trend = direction(bars)
        self.assertEqual(trend.iloc[67],0)
        self.assertEqual(trend.iloc[68],1)
        bars.iloc[66,1] = 0
        self.assertEqual(direction(bars).iloc[68],0)

    def test_price_touch(self):
        sub = [[0,100,100,100,100],[300000,100,101,99,100]]
        for side in (-1,1):
            self.assertEqual(fill(sub,side,100),300000)
            self.assertIsNone(fill(sub,side,100,101))
