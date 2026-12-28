import unittest
from collections import defaultdict

import pandas as pd

from research.carry_recurrence import DAY, KEY, MODES, Recurrence, classify, prepare_for


class RecurrenceTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            ("3Y", 20, "1970-01-01 09:00", "A", "B"),
            ("3Y", 20, "1970-01-01 09:00", "A", "C"),
            ("3Y", 20, "1970-01-08 09:00", "D", "A"),
            ("3Y", 20, "1970-01-08 09:05", "B", "E"),
            ("3Y", 30, "1970-01-08 09:00", "D", "A"),
            ("91D", 20, "1970-01-08 09:00", "D", "A"),
        ]

    def test_batch_boundary_opposite_leg_and_isolation(self):
        labels = classify(pd.DataFrame(self.rows[::-1], columns=KEY))
        self.assertEqual([labels[k] for k in self.rows], ["First", "First", "Repeat",
                                                        "First", "First", "First"])

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            classify(pd.DataFrame(self.rows[:1]*2, columns=KEY))

    def test_partition_and_size(self):
        plan = pd.DataFrame(self.rows[:3], columns=KEY).assign(agreed=[True, False, False], allowed=False)
        signals = defaultdict(list)
        books = {m: Recurrence(m, 20) for m in MODES}
        signals[0, "Base", 20] = [(1, "A", "B"), (2, "A", "C")]
        signals[7*DAY, "Base", 20] = [(3, "D", "A")]
        prepare_for(plan, classify(plan))(list(books.values()), {}, signals, 0, 8*DAY)
        for t, mode in ((0, "First"), (7*DAY, "Repeat")):
            self.assertEqual(signals[t, mode, 20], signals[t, "Half", 20])
            self.assertEqual(len(signals[t, "First", 20]+signals[t, "Repeat", 20]),
                             len(signals[t, "Base", 20]))
        self.assertEqual(books["First"].entry_fraction("A", "B", 0), .005)
        self.assertEqual(books["Repeat"].entry_fraction("D", "A", 7*DAY), .0025)
