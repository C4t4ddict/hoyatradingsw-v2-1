import unittest
from research.shock_study import scenario


class Shock(unittest.TestCase):
    def test_gap(self):
        self.assertFalse(scenario(1,3,.20,0)["breach"])
        self.assertTrue(scenario(1,5,.20,0)["breach"])
        self.assertGreater(scenario(-1,5,.05,.02)["loss_without_liquidation_pct"], 3.5)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            scenario(1,5,-1,0)
