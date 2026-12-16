import unittest
from unittest.mock import patch
from sentiment_filter import permits, filter_entry


class Filter(unittest.TestCase):
    def test_direction_and_time(self):
        self.assertTrue(permits(-1, 100, (1,.001), (1,45)))
        self.assertFalse(permits(1, 100, (1,.001), (1,45)))
        for obs in [(1,10),(1,90),(101,50)]:
            self.assertFalse(permits(1,100,(1,0),obs))
        self.assertFalse(permits(1,100,(1,0),(1,50),historical=True))

    @patch("sentiment_filter.read", return_value=[])
    def test_failure(self, read):
        self.assertEqual(filter_entry(dict(side=1),1)["side"],0)
