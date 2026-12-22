import unittest

import pandas as pd

from research.carry_convergence import BasisOnly, Convergence, HOUR, STEP
from research.carry_convergence_audit import check_positions
from tests.test_carry_scan import good
from tests.test_carry_limit import market


def rich(**kw):
    return good(**dict(dict(basis=.007, fo=100.7, f=100.7, high=101.), **kw))


class ConvergenceTests(unittest.TestCase):
    def test_cost_and_close(self):
        b = BasisOnly(401)
        b.step(0, {"A": rich(f=100.)})
        r = b.log[0]
        self.assertEqual(r["reason"], "converged")
        self.assertAlmostEqual(r["cost"], r["qty"]*400.7*.001)
        self.assertAlmostEqual(r["qty"]*100.7, 30.)
        self.assertFalse(b.orders)

    def test_joint_capacity(self):
        b = Convergence(40)
        b.market = lambda c, t: market(spot=100.)
        b.step(0, {"P": rich(), "Q": rich(), **{c: good() for c in "ABCD"}})
        self.assertEqual(len(b.positions), 4)
        self.assertEqual(sum(p.kind == "basis" for p in b.positions.values()), 1)
        self.assertEqual(len(b.orders), 3)

    def test_risk_filter(self):
        for change in (dict(latest=-.0001), dict(basis=.001), dict(fo=100.1), dict(vol=.1)):
            b = BasisOnly(401)
            b.step(0, {"A": rich(**change)})
            self.assertFalse(b.positions)
        b = BasisOnly(401)
        b.step(0, {"A": rich(f=104., high=104.)})
        self.assertEqual(b.log[0]["reason"], "stop")
        self.assertEqual(b.pause["A"], 72*HOUR+STEP)

    def test_time_exit(self):
        b = BasisOnly(401)
        for t in range(0, 24*HOUR, STEP):
            b.step(t, {"A": rich()})
        self.assertEqual(b.log[0]["reason"], "timeout")

    def test_overlap_audit(self):
        g = pd.DataFrame([dict(start="a", end="b", kind="basis")]*2)
        with self.assertRaises(ValueError):
            check_positions(g)
