import unittest
from research.range_replay import hit, replay


class Replay(unittest.TestCase):
    def test_stop_first_and_gaps(self):
        self.assertEqual(hit(dict(side=1,stop=99,target=102),98,103,97),98)
        self.assertEqual(hit(dict(side=-1,stop=101,target=98),100,103,97),101)
        self.assertIsNone(hit(dict(side=1,stop=90,target=110),100,103,97))

    def test_missing(self):
        with self.assertRaises(ValueError):
            replay(dict(klines=[], fundingRate=[]))
