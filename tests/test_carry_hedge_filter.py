import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.carry_hedge_filter import Filter, measure


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.x = pd.DataFrame({0: np.arange(7)*60000, 1: 100, 4: 99, 7: 500, 10: 200})

    def test_ignore_current_and_future(self):
        self.x.loc[5:, [4, 7, 10]] = 10**9
        np.testing.assert_allclose(measure(self.x, 300000), [-.01, .6, 500])

    def test_gap_does_not_backfill(self):
        self.assertTrue(np.isnan(measure(self.x.drop(2), 300000)).all())

    def test_invalid_volume(self):
        self.x.loc[2, 10] = 501
        self.assertTrue(np.isnan(measure(self.x, 300000)).all())

    @patch("research.carry_hedge_filter.history")
    def test_boundaries(self, history):
        for phase, mode in [("Flow", "Limit"), ("FlowFee", "Rebate")]:
            engine = Filter(phase, 20)
            history.return_value = (0, .5, 500)
            self.assertEqual(engine.route("A", 0, 50)[0], mode)
            for inputs in [(0, .5, 499), (.001, .5, 500), (0, .49, 500), (np.nan,)*3]:
                history.return_value = inputs
                self.assertEqual(engine.route("A", 0, 50)[0], "Now")
