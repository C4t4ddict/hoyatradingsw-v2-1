import unittest
from types import SimpleNamespace

import pandas as pd

from research.carry_funding_shock import Shock, SPAN, STEP, changes, offer


class FundingShockTest(unittest.TestCase):
    def test_prefix_and_endpoint(self):
        f = pd.DataFrame(dict(rate=0., fresh=True, close=1., volume=1.),
                         index=range(0, 2*SPAN+2*STEP, STEP))
        f.loc[[0, SPAN, 2*SPAN, 2*SPAN+STEP], "rate"] = [.1, .001, -.002, .4]
        self.assertAlmostEqual(changes(f).loc[2*SPAN], -.003)
        self.assertEqual(changes(f.iloc[:-1]).iloc[-1], changes(f).iloc[-2])
        f.loc[STEP, "fresh"] = False
        self.assertTrue(pd.isna(changes(f).loc[2*SPAN]))
        f.loc[STEP, "fresh"] = True
        f.loc[SPAN, "rate"] = 0.
        self.assertTrue(pd.isna(changes(f).loc[2*SPAN]))
        with self.assertRaises(ValueError):
            changes(f.drop(STEP))

    def test_selection(self):
        self.assertEqual(offer(pd.Series(dict(BTC=.001, A=.002))), [(.001, "A", "BTC")])
        self.assertEqual(offer(pd.Series(dict(BTC=0., A=.002, B=-.003))), [(.003, "BTC", "B")])
        self.assertFalse(offer(pd.Series(dict(BTC=.001, A=.0019))))
        self.assertFalse(offer(pd.Series(dict(BTC=float("nan"), A=.01))))

    def test_restart(self):
        book = Shock("Follow", 20, STEP)
        row = SimpleNamespace(open=1., close=1., high=1., low=1., fresh=True, rate=0.)
        rows = dict(BTC=row, A=row)
        signal = [(.002, "A", "BTC")]
        book.step(rows, signal, 0, leaving={"BTC"})
        book.enter(rows, signal, 9*SPAN)
        self.assertFalse(book.positions)
        book.enter(rows, signal, 9*SPAN+STEP)
        p, = book.positions
        self.assertAlmostEqual(p.qty_l, book.cash*.0035/2)
        self.assertFalse(book.exit_signal(p, rows, p.start+SPAN-2*STEP, 0))
        self.assertEqual(book.exit_signal(p, rows, p.start+SPAN-STEP, 0), "timeout")
