from unittest import TestCase

from research.carry_allocation import allocation


class RiskAllocationTest(TestCase):
    def test_limits(self):
        cap, w = allocation(.01, 200000, .1, .008, .001, 0)
        self.assertEqual((cap, w), (.2, .02))
        self.assertLessEqual(w*(.05+.004), .0015)
        for v in (.1, float("nan")):
            self.assertEqual(allocation(v, 200000, .1, .008, .001, 0), (0., 0.))

    def test_shrink(self):
        for v, d, corr, edge, dd in [(.06, 2e5, .1, .01, 0), (.01, 1e5, .1, .01, 0),
                                     (.01, 2e5, .9, .01, 0), (.01, 2e5, .1, .004, 0),
                                     (.01, 2e5, .1, .01, .016)]:
            self.assertLess(allocation(v, d, corr, edge, .001, dd)[1], .02)
