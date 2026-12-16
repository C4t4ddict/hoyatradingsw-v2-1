import unittest
from research.meta_barriers import label, study


class Barriers(unittest.TestCase):
    def test_priority(self):
        self.assertAlmostEqual(label([[0,100,104,98,101,1]],1), -.012)
        self.assertAlmostEqual(label([[0,100,104,100,101,1]],1), .018)
        self.assertAlmostEqual(label([[0,100,100,100,100,1]],1), -.002)

    def test_refuse_short_series(self):
        with self.assertRaises(ValueError):
            study([])
