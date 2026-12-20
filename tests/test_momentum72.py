import unittest

import pandas as pd
from research.momentum72 import breakout


def bars():
    return pd.DataFrame(dict(high=100.2,low=99.8,close=100.,quote=10.),
                        index=[i*900000 for i in range(100)])


class MomentumTest(unittest.TestCase):
    def test_two_sides_and_asof(self):
        for side in (-1,1):
            x = bars()
            x.iloc[-2] = [100.5,99.5,100+.4*side,15]
            self.assertEqual(breakout(x).side.iloc[-1],side)
            x.iloc[-1] = [120,10,50,0]
            self.assertEqual(breakout(x).side.iloc[-1],side)
            x.iloc[-2,-1] = 14
            self.assertEqual(breakout(x).side.iloc[-1],0)

    def test_shock_and_gap(self):
        x = bars()
        x.iloc[-2] = [110,100,109,100]
        self.assertEqual(breakout(x).side.iloc[-1],0)
        with self.assertRaises(ValueError):
            breakout(x.drop(900000))
