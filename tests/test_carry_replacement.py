import unittest
from types import SimpleNamespace

from research.carry_pairs import Pair
from research.carry_replacement import HOUR, STEP, WINDOW, Replacement, compare


class ReplacementTests(unittest.TestCase):
    def setUp(self):
        self.b = Replacement("FixedGateSwap", 20)
        self.b.end = WINDOW+2*HOUR
        self.b.sources[WINDOW, "SOL", "BTC"] = "gate"
        self.b.edges[WINDOW, "SOL", "BTC"] = 300.
        self.b.positions.append(Pair(0, "spot:BTC", "BTC", 100, 100, .5, .5, 3000, 1, False))
        self.b.last_net = .3
        self.offer = [(1e-12, "SOL", "BTC")]

    @staticmethod
    def rows(spot):
        return {c: SimpleNamespace(open=100., close=spot if c.startswith("spot") else 100.,
                                   low=100., high=100., fresh=True, rate=0.)
                for c in ("spot:BTC", "BTC", "SOL")}

    def test_threshold(self):
        self.assertEqual(compare(WINDOW-1, 1., 1., .1, .2), "short_history")
        self.assertEqual(compare(WINDOW, 0., 1., .1, .2), "nonpositive")
        self.assertEqual(compare(WINDOW, 1., .5, .25, .25), "retain")
        self.assertEqual(compare(WINDOW, 1., .2, -1., .25), "retain")

    def test_past_only(self):
        self.b.paid.extend([(-STEP, 1.), (0, .02)])
        self.b.replay(WINDOW, self.rows(101), self.offer, [], {}, False)
        self.assertEqual(self.b.reviews[0]["paid"], .02)
        self.assertEqual(self.b.log[0]["reason"], "replace")
        self.assertFalse(self.b.positions)
        self.b.replay(WINDOW+STEP, self.rows(100), [], [], {}, False)
        self.assertEqual(self.b.positions[0].start, WINDOW+STEP)
        self.assertEqual(self.b.reviews[0]["outcome"], "filled")

    def test_loss_cancels(self):
        self.b.replay(WINDOW, self.rows(100), self.offer, [], {}, False)
        self.assertEqual(self.b.reviews[0]["choice"], "request")
        self.assertEqual(self.b.reviews[0]["outcome"], "pause")
        self.assertFalse(self.b.pending)
        self.assertEqual(self.b.resume["BTC"], 2*WINDOW+STEP)

    def test_natural_exit_precedes_request(self):
        self.b.replay(WINDOW, self.rows(101), self.offer, [], {"BTC": "timeout"}, False)
        self.assertFalse(self.b.pending)
        self.assertEqual(self.b.reviews[0]["outcome"], "other_exit")

    def test_boundary(self):
        self.b.end = WINDOW+HOUR
        self.b.replay(WINDOW, self.rows(101), self.offer, [], {}, False)
        self.assertEqual(self.b.reviews[0]["choice"], "boundary")
        self.assertTrue(self.b.positions)

    def test_reconcile_rejects_missing_fill(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        import pandas as pd
        from research.carry_replacement import reconcile

        self.b.replay(WINDOW, self.rows(101), self.offer, [], {}, False)
        self.b.replay(WINDOW+STEP, self.rows(100), [], [], {}, False)
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for name, values in [("reviews", self.b.reviews), ("journal", self.b.log)]:
                pd.DataFrame(values).assign(period="3Y", phase=self.b.phase, bp=self.b.bp).to_csv(
                    root/(name+".csv"), index=False)
            with self.assertRaisesRegex(ValueError, "invalid handoff"):
                reconcile(root)
