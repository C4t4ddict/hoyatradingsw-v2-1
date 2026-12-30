import unittest
from types import SimpleNamespace

import numpy as np
import pandas as pd

from research.carry_cointegration import DAY, N, STEP, Signal, Spread, fit, schedule


def sample():
    rng = np.random.default_rng(712)
    x = np.cumsum(rng.normal(0., .01, N))
    e = rng.normal(0., .003, N)
    for i in range(1, N):
        e[i] += .9*e[i-1]
    return np.column_stack([.2+1.1*x+e, x])


class CointegrationTests(unittest.TestCase):
    def test_residual_stat_matches_direct_regression(self):
        values = sample()
        (_, _, alpha, beta, sd, stat, half), = fit(values)
        x = np.column_stack([np.ones(N), values[:, 1]])
        coef = np.linalg.lstsq(x, values[:, 0], rcond=None)[0]
        np.testing.assert_allclose([alpha, beta], coef)
        residual = values[:, 0]-x@coef
        prev = residual[:-1]
        change = np.diff(residual)
        slope = prev@change/(prev@prev)
        se = np.sqrt(np.sum((change-slope*prev)**2)/(N-2)/(prev@prev))
        self.assertAlmostEqual(stat, slope/se)
        self.assertAlmostEqual(sd, residual.std())
        self.assertAlmostEqual(half, -15*np.log(2)/np.log1p(slope))

    def test_future_prices_cannot_change_signal(self):
        values = sample()
        (_, _, a, b, sd, *_), = fit(values)
        self.assertLess(abs(values[-1, 0]-a-b*values[-1, 1]), 2.5*sd)
        prices = np.vstack([values, [a+3*sd, 0.], np.zeros((30, 2))])
        frames = {}
        for c, col in zip("AB", prices.T):
            series = np.exp(np.repeat(col, 3))
            frames[c] = pd.DataFrame(dict(close=series, fresh=True, volume=50000.),
                                     index=np.arange(len(series))*STEP)
        t = 7*DAY+3*STEP
        s = schedule(frames, {}, 0, 7*DAY+93*STEP)[t]
        self.assertAlmostEqual(s[0].z, 3.)
        frames["A"].loc[t:, "close"] = 900.
        self.assertEqual(schedule(frames, {}, 0, 7*DAY+93*STEP)[t], s)
        frames["A"].loc[0, "fresh"] = False
        self.assertNotIn(t, schedule(frames, {}, 0, 7*DAY+93*STEP))

    def test_orientation_and_half_recovery(self):
        rows = {c: SimpleNamespace(open=1.) for c in "AB"}
        for z in (-3., 3.):
            b = Spread("Hedge", 20, STEP)
            b.probe.add("A")
            b.enter(rows, [Signal("A", "B", 0., 1.25, .01, -5., 90., z)], 0)
            p, = b.positions
            sizes = {p.long: p.qty_l, p.short: p.qty_s}
            self.assertEqual(sizes, {"A": 6., "B": 7.5})
            self.assertEqual(p.long, "A" if z < 0 else "B")

    def test_filtered_and_delayed_exit(self):
        rows = {c: SimpleNamespace(open=1., close=1.) for c in "AB"}
        for phase in ("Hedge", "Equal", "Loose"):
            b = Spread(phase, 20, STEP)
            b.enter(rows, [Signal("A", "B", 0., 1.2, .01, -4., 90., 3.)], 0)
            self.assertEqual(bool(b.positions), phase == "Loose")
        p, = b.positions
        self.assertFalse(b.exit_signal(p, rows, 0, 0.))
        self.assertEqual(b.exit_signal(p, rows, STEP, 0.), "revert")
