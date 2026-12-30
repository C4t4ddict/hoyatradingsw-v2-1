import unittest

import numpy as np

from research.carry_joint_bound import alternatives, upper


class JointBoundTests(unittest.TestCase):
    def test_limits_apply_separately(self):
        t = np.zeros((10, 1, 3))
        t[:, 0, 0] = .001
        t[:9, 0, 1] = .002
        t[1:, 0, 2] = .003
        w = []
        r = upper(t, witness=w)
        self.assertAlmostEqual(r["target_cap_pct"], 100*(1.026/.976-1))
        self.assertEqual(len(w), 10)
        self.assertFalse(r["excluded"])

    def test_short_with_funding_and_exit(self):
        x = np.array([[100., 100., 100., 100., 0., 1.],
                      [90., 90., 90., 90., 90., 0.]])
        t = alternatives(x, 100., 1., 0., 5000)
        self.assertTrue(np.all((t[:, 0]+t[:, 1])*5000 >= 11-1e-10))

    def test_flat_trades(self):
        x = np.array([[80., 80., 80., 80., 80., 0.],
                      [100., 100., 100., 100., 100., 1.]])
        t = alternatives(x, 0., 0., 0., 5000)
        self.assertGreaterEqual(upper(t[None])["target_cap_pct"], .38-1e-9)
        self.assertTrue((t[:, 1:] == 0).all())

    def test_held_without_trades(self):
        x = np.array([[120., 120., 120., 120., 0., 0.]])
        t = alternatives(x, 100., np.inf, np.inf, 6000)
        self.assertGreaterEqual(upper(t[None])["target_cap_pct"], 20/60)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            upper(np.array([[[0., 0., 1.]]]))
        with self.assertRaises(ValueError):
            alternatives(np.array([[1., 1., 0., 1., 2., 0.]]), 0, 0, 0, 3000)
