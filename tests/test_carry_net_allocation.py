import unittest
from types import SimpleNamespace

import pandas as pd

from research.carry_integrated import STEP
from research.carry_net_allocation import Allocation, history, select


def signal(name, value, count=10, long="X"):
    return SimpleNamespace(strategy=name, long=long, short="B", samples=count, raw=value,
                           clipped=min(value, 300.), size=.005, ratio=1.25)


class AllocationTests(unittest.TestCase):
    def test_exclude_unresolved_and_old(self):
        x = pd.DataFrame(dict(start=["2026-04-01 00:00"]*4, reason=["timeout"]*4,
                              end=["2026-01-01 00:00", "2025-12-31 23:55",
                                   "2026-04-01 00:00", "2026-04-01 00:05"],
                              value=[600., 800., -200., 500.]))
        result = history(x)
        self.assertEqual(result.samples.tolist(), [2]*4)
        self.assertEqual(result.raw.tolist(), [200.]*4)
        self.assertEqual(result.clipped.tolist(), [50.]*4)
        self.assertFalse({"value", "reason", "end"} & set(result.columns))
        x.loc[3, "value"] = -900.
        pd.testing.assert_frame_equal(history(x), result)

    def test_recent_thirty(self):
        x = pd.DataFrame(dict(start=["2026-03-01 00:00"]*32, reason=["timeout"]*32,
                              end=pd.date_range("2026-02-01", periods=32, freq="h").astype(str),
                              value=range(32)))
        result = history(x)
        self.assertEqual(result.samples.iloc[0], 30)
        self.assertEqual(result.raw.iloc[0], 16.5)

    def test_dedup_rank_gate_and_tie(self):
        a, b, c = signal("A", 500.), signal("B", 600.), signal("C", 20., long="Y")
        d = signal("D", 1000., count=9, long="Z")
        batch = [d, c, b, a]
        self.assertEqual(select(batch, "Raw"), [b, c])
        self.assertEqual(select(batch, "Clip"), [a, c])
        self.assertEqual(select(batch, "Buffer"), [a])
        self.assertEqual(select(batch, "All"), [a, c, d])
        self.assertEqual(select([signal("E", 0.)], "Raw"), [])

    def test_shared_probe_ratio_and_exit_event(self):
        b = Allocation("Clip", 20)
        b.probe.add("B")
        b.plan[0, "X", "B"] = signal("A", 10.)
        b.exits = {(STEP*2, 20, "A", 0, "X", "B"): "timeout"}
        rows = {c: SimpleNamespace(open=1., close=1., low=1., high=1., rate=0., fresh=True)
                for c in ("X", "B")}
        b.replay(0, rows, [(1., "X", "B")], [], {}, False)
        p, = b.positions
        self.assertEqual((p.qty_l, p.qty_s), (6., 7.5))
        b.replay(STEP, rows, [], [], {}, False)
        self.assertEqual(b.log[0]["reason"], "shadow_timeout")
        self.assertTrue(b.log[0]["pause"])

    def test_existing_raw_stream_is_untouched(self):
        from collections import defaultdict
        from research.carry_net_allocation import prepare_for
        b = Allocation("Raw", 20)
        signals = defaultdict(list)
        signals[0, "Raw", 20].append((4, "TIA", "UMA"))
        prepare_for({(0, 20): [signal("A", 10.)]}, {})(
            [b], {"X": None, "B": None}, signals, 0, STEP)
        self.assertEqual(signals[0, "Raw", 20], [(4, "TIA", "UMA")])
        self.assertEqual(signals[0, b.signal, 20], [(1, "X", "B")])
