import unittest
from collections import defaultdict
from types import SimpleNamespace

import pandas as pd

from research.carry_gate_overlay import HOUR, STEP, Overlay, contributions, with_gates


class GateOverlayTests(unittest.TestCase):
    def test_conflict(self):
        book = Overlay("FixedGate", 20)
        rows = {c: SimpleNamespace(open=1.) for c in ("BTC", "SOL", "ADA")}
        book.sources[0, "BTC", "SOL"] = "gate"
        book.sources[0, "BTC", "ADA"] = "both"
        book.enter(rows, ([(1e-12, "BTC", "SOL"), (2, "BTC", "ADA")], []), 0)
        p, = book.positions
        self.assertEqual(p.short, "ADA")
        self.assertEqual(book.decisions[0][-1], "blocked")

    def test_probe_and_exit(self):
        book = Overlay("FixedGate", 20)
        book.sources[0, "BTC", "SOL"] = "gate"
        book.probe.add("BTC")
        rows = {c: SimpleNamespace(open=1.) for c in ("BTC", "SOL")}
        book.enter(rows, ([(1e-12, "BTC", "SOL")], []), 0)
        p, = book.positions
        self.assertAlmostEqual(p.qty_l, 5.25)
        self.assertFalse(book.exit_signal(p, rows, HOUR-2*STEP, 0))
        self.assertEqual(book.exit_signal(p, rows, HOUR-STEP, 0), "timeout")

    def test_duplicate(self):
        b = Overlay("SwitchGate", 20)
        b.sources[0, "BTC", "SOL"] = "both"
        orders = defaultdict(list)
        orders[0, "Repeat", 20].append((1., "BTC", "SOL"))
        extra = pd.DataFrame([dict(t=0, phase=b.phase, bp=20, long="BTC", short="SOL")])
        with_gates(lambda *args: None, extra)([b], {}, orders, 0, HOUR)
        self.assertEqual(orders[0, b.phase, 20], [(1., "BTC", "SOL")])
        self.assertEqual(b.sources[0, "BTC", "SOL"], "both")

    def test_impact(self):
        data = pd.DataFrame([dict(period="3Y", bp=20, phase=p, source=k, net=v)
                             for p, k, v in [("Repeat", "carry", 10), ("FixedGate", "carry", 4),
                                             ("FixedGate", "gate", 2)]])
        row = contributions(data).query("phase=='FixedGate'").iloc[0]
        self.assertEqual((row.direct, row.base_change, row.difference), (2, -6, -4))
