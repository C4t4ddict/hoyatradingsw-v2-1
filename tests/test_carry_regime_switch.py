import unittest
from types import SimpleNamespace

from research.carry_regime_switch import Tracker, directions, regime, STEP, HOUR


class RegimeSwitchTests(unittest.TestCase):
    def setUp(self):
        self.e = dict(coin="SOL", diff=.03, score=.03, group="Extend")

    def test_regime_edges(self):
        self.assertEqual([regime(x) for x in (-.06, -.02, 0., .02, .06, float("nan"))],
                         ["Pause", "Bear", "Range", "Bull", "Pause", "Pause"])

    def test_direction(self):
        self.assertFalse(directions(self.e, "Pause", "Fixed"))
        self.assertFalse(directions(self.e, "Bear", "Switch"))
        self.assertEqual(directions(self.e, "Bull", "Switch")[0][1:], ("SOL", "BTC"))
        self.assertEqual(directions(self.e, "Range", "Switch")[0][1:], ("BTC", "SOL"))
        self.assertEqual(directions(self.e, "Range", "Fixed")[0][1:], ("SOL", "BTC"))
        self.e["diff"] *= -1
        self.assertEqual(directions(self.e, "Bear", "Switch")[0][1:], ("BTC", "SOL"))

    def test_completed_only(self):
        tracker = Tracker("3Y")
        history = tracker.history["Fixed", 20, "Bull"]
        history.extend([20.]*9)
        row = SimpleNamespace(open=1., close=1., high=1., low=1., fresh=True, rate=0.)
        self.assertFalse(tracker.begin(0, self.e, "Bull", "Fixed", 20)[1])
        for t in range(0, HOUR, STEP):
            self.assertEqual(len(history), 9)
            tracker.close_bar(dict(SOL=row, BTC=row), t)
        self.assertAlmostEqual(history[-1], -40.)
        self.assertTrue(tracker.begin(HOUR, self.e, "Bull", "Fixed", 20)[1])
        self.assertFalse(tracker.begin(HOUR, self.e, "Bull", "Fixed", 30)[1])
        self.assertFalse(tracker.begin(HOUR, self.e, "Range", "Fixed", 20)[1])
        self.assertFalse(tracker.begin(HOUR, self.e, "Bull", "Switch", 20)[1])

    def test_rolling_and_strict_threshold(self):
        tracker = Tracker("91D")
        history = tracker.history["Switch", 30, "Bull"]
        history.extend([900.]+[10.]*30)
        self.assertFalse(tracker.begin(0, self.e, "Bull", "Switch", 30)[1])
        self.assertEqual(tracker.log[-1]["count"], 30)

    def test_detects_future_record(self):
        import pandas as pd
        from research.carry_regime_switch import audit_edges

        data = pd.DataFrame([dict(period="3Y", strategy="Fixed", bp=20, state="Bull",
                                  start=t, end=t+2, eligible=True, net_bp=50.,
                                  count=0, edge_bp=float("nan"), passed=False)
                             for t in (0, 1)])
        audit_edges(data)
        data.loc[1, "count"] = 1
        with self.assertRaises(AssertionError):
            audit_edges(data)
