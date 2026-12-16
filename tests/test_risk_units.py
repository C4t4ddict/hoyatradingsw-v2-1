import unittest

from signal_quality import analyze_market_regime
from strategy_governance import StrategyRegistry
from strategy_validation import performance_metrics


class RiskUnits(unittest.TestCase):
    def test_bar_frequency(self):
        prices = [100, 102] * 40
        self.assertEqual(analyze_market_regime(prices)["volatility"], "normal")
        self.assertEqual(analyze_market_regime(prices, periods_per_year=2190)["volatility"], "high")

    def test_drawdown(self):
        self.assertAlmostEqual(performance_metrics([-.2, .1])["max_drawdown_pct"], 20)
        for value in (-45, 45, float("nan"), None):
            failures = StrategyRegistry._gate_failures(None, "candidate", {"max_drawdown_pct": value}, {})
            self.assertIn("drawdown gate not met", failures)
