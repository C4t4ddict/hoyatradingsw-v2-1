import unittest

import numpy as np

from research.carry_ceiling import hindsight, windows


class FundingDiagnosticTests(unittest.TestCase):
    def test_four_slots(self):
        rates = np.array([[.01, .02, .03, .04, .05, -.08], [-.01]*6])
        np.testing.assert_allclose(hindsight(rates), [.02*.14, 0])
        np.testing.assert_allclose(hindsight(rates, True), [.02*.2, .02*.04])

    def test_complete_windows(self):
        np.testing.assert_allclose(windows([100, 110, 115, 105, 99]), [5, -10])
        self.assertEqual(len(windows(np.ones(1097))), 1094)
        self.assertEqual(len(windows(np.ones(92))), 89)

    def test_invalid(self):
        for values in ([1, 2, 3], [1, 2, 3, 0], [1, 2, 3, np.nan]):
            with self.assertRaises(ValueError):
                windows(values)
        with self.assertRaises(ValueError):
            hindsight(np.array([[np.nan]]))
