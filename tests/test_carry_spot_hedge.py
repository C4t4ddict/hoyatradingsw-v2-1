from types import SimpleNamespace
import unittest
from unittest.mock import patch

from research.carry_spot_hedge import SpotHedge, execution


class HedgeTests(unittest.TestCase):
    def test_touch_is_not_fill(self):
        data = (100., 100.*.9998, 1000., 101., 100., 101.)
        self.assertEqual(execution("Limit", 50., data), (101., 101., "fallback"))

    def test_sell_volume_and_strict_crossing(self):
        data = (100., 99., 500., 101., 101., 100.)
        self.assertEqual(execution("Limit", 50., data), (99.98, 101., "passive"))
        self.assertEqual(execution("Limit", 51., data), (101., 101., "fallback"))
        self.assertEqual(execution("Miss", 50., data), (101., 101., "fallback"))

    def test_instant_does_not_use_second_minute(self):
        self.assertEqual(execution("Now", 50., (100., 95., 500., 200., 102., 150.)),
                         (100., 102., "instant"))

    @patch("research.carry_spot_hedge.quotes", return_value=(100., 99., 500., 101., 100., 102.))
    def test_costs_quantity_and_unhedged_loss(self, _):
        order = SimpleNamespace(coin="X", outcome="filled", amount=50., limit=100.,
                                hedge=100., high=100., offset=.0002)
        rows = {"spot:X": SimpleNamespace(open=100.)}
        for mode in ("Limit", "Rebate", "Miss"):
            b = SpotHedge(mode, 20)
            b.enter(rows, ([], [order]), 0)
            p, = b.positions
            self.assertEqual((p.qty_l, p.qty_s), (.5, .5))
            self.assertAlmostEqual(p.entry_saving, .04+(.0008*49.99 if mode == "Rebate" else 0))
            self.assertAlmostEqual(p.worst, -1.01/3000)

    @patch("research.carry_spot_hedge.quotes", return_value=(100., 99., 0., 125., 100., 125.))
    def test_no_retroactive_size_reduction(self, _):
        order = SimpleNamespace(coin="X", outcome="filled", amount=50., limit=100.,
                                hedge=100., high=100., offset=.0002)
        with self.assertRaisesRegex(ValueError, "entry cap"):
            SpotHedge("Miss", 20).enter({"spot:X": SimpleNamespace(open=100.)}, ([], [order]), 0)

    def test_break_even_uses_executed_volume_only(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import pandas as pd
        from research.carry_spot_hedge import execution_impact
        g = pd.DataFrame(dict(phase="Limit", period="3Y", bp=20, short="X", start="t",
                              fill=["passive", "fallback"], instant=100., long_entry=[99.98, 100.2],
                              qty_l=[2., 1.], naked_pct=0.))
        with TemporaryDirectory() as folder:
            execution_impact(g, Path(folder))
            x = pd.read_csv(Path(folder)/"break_even.csv").iloc[0]
        self.assertAlmostEqual(x.discount_needed_bp, 10000*.16*1.001/199.96)
