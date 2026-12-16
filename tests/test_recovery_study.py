import unittest

import pandas as pd

from research.recovery_study import diagnostics


class Diagnostics(unittest.TestCase):
    def test_distinguish_halts_from_inactivity(self):
        index = pd.date_range("2025-01-01", periods=6, freq="4h", tz="UTC")
        frame = pd.DataFrame(dict(a=[1000, 840, 840, 840, 845, 850], b=[1000, 840, 840, 840, 840, 840],
                                  a_phase=["normal", "waiting", "waiting", "probe", "probe", "waiting"],
                                  a_cost=[0, 1, 0, 0, 1, 0], a_fills=[1, 0, 0, 0, 1, 0]), index=index)
        result = diagnostics(frame, "a", "b")
        self.assertEqual(result["delta_usdt"], 10)
        self.assertEqual(result["waiting_bars"], 3)
        self.assertEqual(result["longest_wait_bars"], 2)
        self.assertEqual(result["longest_no_fill_bars"], 3)
        self.assertEqual(result["probe_entries"], 1)
        self.assertEqual(len(result["episodes"]), 2)
