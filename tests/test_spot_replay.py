import unittest

from research.spot_replay import BAR, START, SYMBOLS, replay, validate, dynamic_weights


class Replay(unittest.TestCase):
    def setUp(self):
        self.data = {key: [[START + i*BAR, 100+i, 101+i, 99+i, 100+i, 1]
                           for i in range(1210)] for key in SYMBOLS}
        self.data.update(end=START + 1210*BAR, funding=[])

    def test_gap_and_invalid_price(self):
        rows = self.data[SYMBOLS[0]]
        rows[-1][4] = float("nan")
        with self.assertRaises(ValueError):
            validate(self.data)
        rows.pop()
        with self.assertRaises(ValueError):
            validate(self.data)

    def test_timing_cost_and_causality(self):
        frame = replay(self.data)
        self.assertEqual(frame.paper_1_fills.iloc[:2].sum(), 0)
        self.assertGreater(frame.paper_1_fills.iloc[2], 0)
        self.assertGreater(frame.paper_3_cost.iloc[2], frame.paper_1_cost.iloc[2])
        self.data[SYMBOLS[0]][-1][3:5] = [1, 2]
        self.assertTrue(frame.iloc[:-1].equals(replay(self.data).iloc[:-1]))

    def test_restart_resets_cash(self):
        frame = replay(self.data, 1204)
        self.assertEqual(frame.paper_1.iloc[0], 1000)
        self.assertEqual(len(frame), 6)

    def test_cap_and_inactive_asset(self):
        for k in SYMBOLS:
            for i, row in enumerate(self.data[k]):
                row[4] = 100 + (i % 2)*10
        weights = dynamic_weights(self.data, {k: {"active": k != SYMBOLS[-1]} for k in SYMBOLS}, 1)
        self.assertEqual(weights[SYMBOLS[-1]], 0)
        self.assertLess(sum(weights.values()), .05)

    def test_recovery_study_matches_baseline_and_uses_only_past_prices(self):
        frame = replay(self.data, recovery_study=True)
        self.assertTrue(frame.paper_1.equals(replay(self.data).paper_1))
        self.assertTrue(frame.paper_1.equals(frame.recovery_1))
        self.assertEqual(len(frame.filter(regex="_phase$").columns), 21)
        self.data[SYMBOLS[-1]][-1][3:5] = [1, 2]
        updated = replay(self.data, recovery_study=True)
        self.assertTrue(frame.iloc[:-1].equals(updated.iloc[:-1]))

    def test_ewma_recent_shock_reduces_exposure(self):
        from research.spot_replay import ewma_targets
        signals = {k: {"active": k != SYMBOLS[1]} for k in SYMBOLS}
        before = ewma_targets(self.data, signals, 1)
        self.data[SYMBOLS[0]][-1][4] *= 1.2
        after = ewma_targets(self.data, signals, 1)
        self.assertLess(after[SYMBOLS[0]], before[SYMBOLS[0]])
        self.assertEqual(after[SYMBOLS[1]], 0)
        self.assertLessEqual(sum(after.values()), 1)
