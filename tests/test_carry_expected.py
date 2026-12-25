from unittest import TestCase

import numpy as np
import pandas as pd

from research.carry_expected import features, plan, predict
from research.carry_expected_audit import validate_folds


def sample():
    g = pd.DataFrame(dict(period="3Y", bp=20, start="2025-01-02 00:00", end="2025-01-02 12:00",
                          net=1., qty_l=1., long_entry=100., move=.04, sigma=.02, hedge_move=.005,
                          impact=.1, hedge_impact=.01, rate_s=.001, rate_l=0., alternative_me_fng=45),
                     index=range(104))
    g.loc[100, ["start", "end"]] = ["2025-01-29 01:00", "2025-01-29 09:00"]
    g.loc[101, ["start", "end"]] = ["2025-02-01 09:00", "2025-02-01 21:00"]
    g.loc[102:, "period"] = "91D"
    g.loc[102, ["start", "end"]] = ["2026-10-01 09:00", "2026-10-01 21:00"]
    g.loc[103, ["start", "end"]] = ["2026-12-01 09:00", "2026-12-01 21:00"]
    return g


class ExpectedTest(TestCase):
    def test_excludes_boundary_and_cold_start(self):
        f = plan(sample())
        validate_folds(f)
        self.assertTrue(f.iloc[:101].Raw.isna().all())
        self.assertEqual(f.iloc[101].samples, 100)
        self.assertAlmostEqual(f.iloc[101].Raw, 100.)

    def test_frozen_recent(self):
        g = sample()
        original = plan(g)
        g.loc[102:, "net"] = -900
        changed = plan(g)
        np.testing.assert_allclose(original.Raw, changed.Raw, equal_nan=True)
        self.assertEqual(changed.iloc[-1].samples, 102)
        changed.loc[103, "anchor"] += 1
        with self.assertRaises(ValueError):
            validate_folds(changed)

    def test_labels_not_features(self):
        g = sample()
        expected = features(g)
        g["net"] *= -1
        g["end"] = "2030-01-01"
        np.testing.assert_array_equal(expected, features(g))

    def test_outlier_and_constant_features(self):
        x = np.ones((10, 3))
        y = np.array([0.]*9+[20000.])
        self.assertEqual(predict(x, y, x)[0], 2000.)
        self.assertEqual(predict(x, y.clip(-1000, 1000), x)[0], 100.)
