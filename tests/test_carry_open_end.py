import unittest

import numpy as np

from research.carry_open_end import RATES, limits, scaled, spans, upper


class OpenEndTests(unittest.TestCase):
    def setUp(self):
        self.x = np.array([[0., 0., 0., 0., 0., 0.],
                           [100., 100., 100., 100., 100., 0.],
                           [110., 110., 110., 110., 220., 1.]])

    def test_calendars(self):
        items = list(spans())
        self.assertEqual(len(set(items)), 155)
        self.assertEqual(sum(j-i == 3 for i, j in items), 29)
        self.assertIn((1, 31), items)
        self.assertTrue(all(i >= 0 and j <= 31 and (j-i) % 3 == 0 for i, j in items))

    def test_end_has_inventory(self):
        self.assertEqual(limits(self.x, 2, 3, False), (1., 3.))
        self.assertEqual(limits(self.x, 1, 2, False), (0., 1.))
        self.assertEqual(limits(self.x, 2, 3, True), (np.inf, np.inf))

    def test_no_future_volume(self):
        values = list(scaled(self.x, 1, 2, 0., 5000.))
        self.x[2] = 1e6
        np.testing.assert_allclose(values, list(scaled(self.x, 1, 2, 0., 5000.)))

    def test_profit_with_terminal_position(self):
        for rate, terms in zip(RATES, scaled(self.x, 2, 3, 0., 5000.)):
            r = upper(terms[None])
            self.assertGreaterEqual(r["target_cap_pct"], 100*rate*9/5000-1e-9)

    def test_inherited_does_not_need_turnover(self):
        x = self.x[1:].copy()
        x[:, 4] = 0.
        for terms in scaled(x, 1, 2, 0., 5000.):
            self.assertGreaterEqual(upper(terms[None])["target_cap_pct"], 100*9/5000-1e-9)

    def test_invalid_price(self):
        self.x[1, 2] = 0
        with self.assertRaises(ValueError):
            limits(self.x, 1, 3, False)

    def test_rate_inversion(self):
        from research.carry_open_end import required_rate
        terms = np.array([[[.4, .01, .02]]])
        proof = []
        rate = required_rate(terms, 10, proof)
        self.assertAlmostEqual(rate, 100*(1.1*.98-1.01)/.4)
        self.assertAlmostEqual(proof[0][1], .4)
        self.assertEqual(required_rate(terms, 1., []), 0.)
