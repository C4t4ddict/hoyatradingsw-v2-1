import unittest
from types import SimpleNamespace

import pandas as pd

from research.carry_flow import feature, rank, Flow, STEP
from research.carry_flow_audit import check
from research.carry_flow_sample import compare, START


class FlowTests(unittest.TestCase):
    def test_trade_sign_and_half_open_intervals(self):
        trades = pd.DataFrame(dict(transact_time=[START, START+9999, START+10000, START+300000],
                                   quantity=[6., 2., 8., 10.], is_buyer_maker=[False, True, True, False]))
        x = compare([trades.iloc[:1], trades.iloc[1:]])
        self.assertEqual(x.oi10.iloc[0], .5)
        self.assertEqual(x.oi300.iloc[0], -.25)
        self.assertTrue(pd.isna(x.oi10.iloc[1]))

    def test_no_lookahead(self):
        x = pd.DataFrame(dict(volume=[50000.]*290, quantity=10., buy=5.))
        x.loc[288, ["volume", "buy"]] = [100000., 9.]
        self.assertTrue(pd.isna(feature(x).iloc[288]))
        self.assertAlmostEqual(feature(x).iloc[289], .8)
        x.loc[289, ["volume", "buy"]] = [9000000., 0.]
        self.assertAlmostEqual(feature(x).iloc[289], .8)
        x.loc[288, "quantity"] = 0.
        self.assertTrue(pd.isna(feature(x).iloc[289]))

    def test_sides_and_exit_bar(self):
        def row(flow, fresh=True):
            return SimpleNamespace(open=1., high=1., low=1., close=1., rate=0., flow=flow, fresh=fresh)
        rows = {"A": row(.4), "B": row(-.5), "C": row(.9, False)}
        b = Flow("Q8", 20)
        self.assertEqual(rank(rows), [(.9, "A", "B")])
        b.step(rows, rank(rows), STEP, rows)
        self.assertFalse(b.entry)
        df = pd.DataFrame(b.log)
        check(df, b)
        with self.assertRaises(ValueError):
            check(df, Flow("C8", 20))

    def test_unknown_direction(self):
        with self.assertRaises(ValueError):
            compare([pd.DataFrame(dict(transact_time=[START], quantity=[3.], is_buyer_maker=["?"]))])
