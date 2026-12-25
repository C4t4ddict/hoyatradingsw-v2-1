from unittest import TestCase

import numpy as np
import pandas as pd

from research.carry_signal_bound import curves, gain


class BoundTests(TestCase):
    def test_inherited_uses_only_increment(self):
        net = np.array([0, .4, .3, .5, .7])
        a, b = gain(net, net, 1, 3)
        self.assertAlmostEqual(a, .1/.97)
        self.assertEqual(a, b)
        self.assertEqual(gain(net, net, 1, 2), (0., 0.))

    def test_declining_exit_fee_reserve(self):
        net = np.array([0., -.02, -.01])
        free = np.zeros(3)
        a, b = gain(net, free, 1, 2)
        self.assertGreater(a, 0)
        self.assertEqual(a, b)

    def test_settlement_and_passive_fee(self):
        a = pd.DataFrame(dict(open=[10., 10.], close=[10., 10.], rate=[0., .01]))
        b = pd.DataFrame(dict(open=[20., 20.], close=[20., 20.], rate=[.9, .02]))
        net, gross = curves(a, b, False, 10., 20., 20)
        np.testing.assert_allclose(gross, [0, 0, .01])
        np.testing.assert_allclose(net, [0, -.004, .006])
        net, gross = curves(a, b, True, 10., 20., 20)
        np.testing.assert_allclose(gross, [0, 0, .02])
        self.assertAlmostEqual(net[-1], .02-.003+.0008)

    def test_window_does_not_use_next_bar(self):
        x = np.array([0., -.2, -.1, 5.])
        self.assertEqual(gain(x, x, 0, 2), (0., 0.))
        with self.assertRaises(ValueError):
            gain(x, x, 0, 4)
