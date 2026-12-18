import unittest
from unittest.mock import patch
import requests
from entry_confirmation import FIVE, confirmation, screen
from timeframe_entry import HISTORY, BAR


class Confirm(unittest.TestCase):
    def setUp(self):
        self.end = HISTORY*BAR
        self.rows = [[i*BAR,100,102,98,100,10] for i in range(HISTORY)]

    def check(self, side=1, rate=0, offset=0):
        return confirmation(self.rows, [self.end-FIVE+offset,100-side,102,98,100],
                            self.end, side, rate)

    def test_funding_and_volume(self):
        for side in (1,-1):
            self.assertTrue(self.check(side,-side*.001)["confirmed"])
            self.assertFalse(self.check(side,side*.0005)["confirmed"])
        for volume in [4,31]:
            self.rows[-1][-1] = volume
            self.assertFalse(self.check()["confirmed"])

    def test_incomplete_or_adverse(self):
        with self.assertRaises(ValueError):
            self.check(offset=FIVE)
        with self.assertRaises(ValueError):
            self.check(rate=float("nan"))
        self.assertFalse(confirmation(self.rows,[self.end-FIVE,101,102,98,100],
                                      self.end,1,0)["confirmed"])

    @patch("entry_confirmation.requests.get", side_effect=requests.Timeout())
    def test_missing_blocks_entry(self, get):
        result = screen(dict(bar=self.end,side=1,regime="up"))
        self.assertEqual(result["side"],0)
        self.assertEqual(result["regime"],"up")
        self.assertTrue(result["confirmation"]["unavailable"])
