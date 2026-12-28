import unittest

import pandas as pd

from research.carry_capacity import capacity, ceiling, required_nav


class CapacityTests(unittest.TestCase):
    def test_start_floor(self):
        self.assertEqual(required_nav(0), 3000)
        self.assertEqual(required_nav(1), 2910)
        self.assertAlmostEqual(required_nav(3), 3150)
        self.assertAlmostEqual(required_nav(4), 3150*.97)

    def test_favourable_turnover(self):
        self.assertAlmostEqual(ceiling(90, 110, 0, 200), 19.8)
        self.assertEqual(ceiling(100, 100, 0, 500), 0)
        self.assertAlmostEqual(ceiling(100, 100, 1, 200), .8)
        with self.assertRaises(ValueError):
            ceiling(0, 2, 0, 1)

    def test_no_cross_month_price_jump(self):
        frame = pd.DataFrame(dict(coin=["A", "A"], month=["01", "02"], good=[8640, 8640],
                                  low=[2, 4], high=[2, 4], payments=[0, 0], volume=[1, 1]))
        self.assertEqual(capacity(frame), 0)
        frame.loc[0, "good"] -= 1
        self.assertTrue(pd.isna(capacity(frame)))

    def test_monthly_bound_covers_round_trip_and_funding(self):
        from research.carry_capacity import centered
        x = pd.DataFrame(dict(open=[90, 110], close=[90, 110], volume=[90, 110]))
        price, funding = centered(x, pd.Series([0., -.01]))
        self.assertGreaterEqual(price, 20-.2)
        self.assertAlmostEqual(funding, 1.1)
