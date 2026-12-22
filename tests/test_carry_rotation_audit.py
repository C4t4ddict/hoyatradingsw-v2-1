import unittest

import pandas as pd

from research.carry_rotation_audit import reconcile


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.s = pd.Series(dict(bp=20, phase=36, ret=-.24/30, cost=.24, trades=1,
                                stops=0, safe=True, halted=False, dd=.008))
        self.g = pd.DataFrame([dict(qty=.6, spot_open=100., spot_exit=100., perp_open=100.,
                                    perp_exit=100., cost=.24, gross=0., funding=0., net=-.24,
                                    cash=2999.76, reason="boundary", buffer_pct=94., worst_pct=-.008,
                                    before=3000., probe=False, coin="BTC", start="2024-01-01",
                                    end="2024-01-02", pause=True)])
        self.d = pd.DataFrame(dict(nav=[2999.76]))

    def test_cash_and_fee(self):
        reconcile(self.g, self.s, self.d)
        for field in ("cash", "cost", "net", "gross"):
            with self.assertRaises(AssertionError):
                reconcile(self.g.assign(**{field: 1.}), self.s, self.d)

    def test_recovery_and_buffer(self):
        for field, value in (("probe", True), ("buffer_pct", 0)):
            with self.assertRaises(ValueError):
                reconcile(self.g.assign(**{field: value}), self.s, self.d)
