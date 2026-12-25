import unittest
from types import SimpleNamespace

from research.carry_perp_universe import retrieve, epoch, STEP
from research.carry_pullback import Pullback


class PerpTests(unittest.TestCase):
    def test_pages(self):
        start = epoch("2026-05")
        pages = []

        def public(resource, **kwargs):
            self.assertEqual(resource, "markPriceKlines")
            self.assertEqual(kwargs["symbol"], "币安人生USDT")
            pages.append(kwargs["startTime"])
            return [[t, 1., 1.2, .8] for t in range(kwargs["startTime"], kwargs["endTime"], STEP)]

        df = retrieve("币安人生", "2026-05", start+1001*STEP, public)
        self.assertEqual(len(df), 1001)
        self.assertEqual(pages, [start, start+1000*STEP])

    def test_fail_closed(self):
        start = epoch("2026-05")
        for response in ([], [[start+STEP, 1., 1., 1.]], [[start, 1., 1., 1.1]],
                         [[start, 1., float("nan"), 1.]], [[start, 1., 1., 0.]]):
            with self.assertRaises(ValueError):
                retrieve("T", "2026-05", start+STEP, lambda *a, **kw: response)

    def test_contract_denominated_prices(self):
        b = Pullback(44, 20, STEP)
        rows = {"1000PEPE": SimpleNamespace(open=.01), "BTC": SimpleNamespace(open=50000)}
        b.enter(rows, [(1., "1000PEPE", "BTC")], 0)
        self.assertAlmostEqual(b.positions[0].qty_l, 1500)
        self.assertAlmostEqual(b.positions[0].qty_s, .0003)

    def test_attribution_uses_utc_month(self):
        import pandas as pd
        from research.carry_futures_audit import attribute
        j = pd.DataFrame({"long": ["A", "A"], "short": ["B", "B"],
                          "start": ["2025-09-01 08:55", "2025-09-01 09:00"]})
        c = pd.DataFrame({"month": ["2025-08"]*2+["2025-09"]*2,
                          "coin": ["A", "B"]*2, "status": ["loaded"]*3+["unit"]})
        self.assertEqual(attribute(j, c).expanded.tolist(), [False, True])
