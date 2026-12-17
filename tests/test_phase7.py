import unittest

from compound_sizing import target_price
from profit_trail import advance, net_roi
from research.phase7 import intrabar


class Phase7(unittest.TestCase):
    def test_round_trip_and_ratchet(self):
        for side in (-1, 1):
            p = dict(entry=100., side=side, leverage=3, trail_gap=.5)
            for roi, expected in [(9,False),(10,False),(12,False),(11.7,False),(11.5,True)]:
                price = target_price(100,side,3,roi,.0002)
                self.assertAlmostEqual(net_roi(100,side,3,price,.0002),roi)
                self.assertEqual(advance(p,price,.0002),expected)
            self.assertEqual(round(p["floor_roi"],5),11.5)

    def test_gap_and_stop_first(self):
        p = dict(entry=100., side=1, leverage=3, trail_gap=1, loss=3)
        self.assertEqual(intrabar(p,[0,100,106,98,105],0,0),(-3,"stop"))
        self.assertNotIn("peak_roi",p)
        self.assertIsNone(intrabar(p,[0,100,103.6,100,103.6],0,0))
        self.assertEqual(p["floor_roi"],10.)
        roi, reason = intrabar(p,[0,102,110,100,103],0,0)
        self.assertEqual(reason,"trail")
        self.assertLess(roi,10)

    def test_invalid_gap(self):
        for gap in (0,-1,float("nan")):
            with self.assertRaises(ValueError):
                advance(dict(trail_gap=gap),100)
