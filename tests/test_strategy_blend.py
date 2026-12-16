import unittest
from strategy_blend import components, Blend
from paper_engine import FOUR_HOURS_MS
from test_momentum_allocation import bars


class BlendTests(unittest.TestCase):
    def test_signals(self):
        self.assertEqual(components([100]*120+[102]), (False, True))
        self.assertEqual(components([100]*119+[96,98]), (True, False))
        self.assertEqual(components([100]*119+[96,95]), (False, False))

    def test_cap(self):
        decision = Blend().evaluate(bars(), 1200*FOUR_HOURS_MS)
        self.assertLessEqual(sum(decision.target_weights.values()), .86)
        self.assertTrue(all(v["breakout"] for v in decision.signals.values()))
