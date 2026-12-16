import unittest
from unittest.mock import patch
from research.leverage_study import compare


class Leverage(unittest.TestCase):
    @patch("research.leverage_study.replay")
    def test_same_input(self, replay):
        replay.side_effect = lambda data, lev, gate: dict(trades=[dict(margin=300/lev,pnl=1,funding=.1)])
        rows = compare({})
        self.assertEqual([r['peak_margin'] for r in rows],[100,75,60])
        self.assertEqual(rows[0]['wins'],1)
