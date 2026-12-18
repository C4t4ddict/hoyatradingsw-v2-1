import unittest

from range_signal import BAR
from timeframe_entry import HISTORY, context, completed


class Frames(unittest.TestCase):
    def setUp(self):
        self.rows = [[i*BAR,100,102,98,100,1] for i in range(HISTORY)]
        self.end = HISTORY*BAR

    def test_conflict_both_sides(self):
        for side in (1,-1):
            self.rows[-1][4] = 100-side
            self.assertTrue(context(self.rows,self.end,side)["conflict"])
            self.assertTrue(context(self.rows,self.end,-side)["trend_ok"])

    def test_incomplete_hour_excluded(self):
        rows = self.rows[1:]+[[self.end,100,200,20,101.9,1]]
        result = context(rows,self.end+BAR,1)
        self.assertEqual(result["resistance"],102)
        self.assertEqual(result["support"],98)
        self.assertTrue(result["blocked"])
        for width in (4,16,96):
            self.assertEqual(list(completed(rows,self.end+BAR,width,1))[0][3],100)

    def test_stale_and_future(self):
        for offset in (-BAR,BAR,1):
            with self.assertRaises(ValueError):
                context(self.rows,self.end+offset,1)
        with self.assertRaises(ValueError):
            context(self.rows[1:],self.end,1)
