import unittest
from collections import defaultdict
from types import SimpleNamespace

import pandas as pd

from research.carry_integrated import Spot
from research.carry_router import DAY, HOUR, STEP, Router, eligible, setup


class RouterTests(unittest.TestCase):
    def test_embargo_and_trim(self):
        t = 100*DAY
        history = [(t-93*DAY, 100), (t-3*DAY, 3), (t-3*DAY+1, 90),
                   (t-4*DAY, -1), (t-5*DAY, 7), (t+1, 5)]
        self.assertEqual(eligible(history, t), (3, 2))
        self.assertEqual(eligible([], t), (0, 0.))

    def test_no_duplicate_and_rejection(self):
        books = [Router(m, 20) for m in ("Half", "Gate", "Plus")]
        plan = pd.DataFrame([dict(start="1970-01-01 09:00", long=c, short="B", bp=20,
                                  agreed=c == "A", allowed=c == "A") for c in ("A", "C")])
        signals = defaultdict(list)
        signals[0, "Base", 20] = [(1, "A", "B"), (2, "C", "B")]
        extra = SimpleNamespace(start="1970-01-01 09:00", bp=20, long="A", short="B")
        setup(plan, [extra])(books, {}, signals, 0, DAY)
        self.assertEqual(len(signals[0, "Half", 20]), 2)
        self.assertEqual(signals[0, "Plus", 20], [(1, "A", "B")])
        self.assertEqual(signals[0, "Gate", 20], [(1, "A", "B")])
        self.assertEqual(books[0].entry_fraction("C", "B", 0), .0025)
        self.assertEqual(books[0].entry_fraction("A", "B", 0), .005)

    def test_early_timeout(self):
        book = Router("Plus", 20)
        book.sources[0, "A", "BTC"] = "early"
        rows = dict.fromkeys(["A", "BTC"], Spot(10., 10., 10., 10., True, 0.))
        for t in range(0, 6*HOUR, STEP):
            self.assertFalse(book.log)
            book.replay(t, rows, [] if t else [(1., "A", "BTC")], [], {}, False)
        self.assertEqual(book.log[0]["source"], "early")
        self.assertEqual(book.log[0]["reason"], "timeout")
        self.assertIn("BTC", book.probe)
