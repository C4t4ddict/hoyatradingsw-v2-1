import sqlite3
import tempfile
import unittest
from pathlib import Path

from parallel_campaign import advance, BAR_MS
from test_momentum_allocation import bars


class Sessions(unittest.TestCase):
    def test_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp)/"paper.db"
            for n in range(1200,1204):
                first = advance(bars(n), n*BAR_MS+1, path=db)
                self.assertEqual(first, advance(bars(n), n*BAR_MS+2, path=db))
            self.assertEqual(len(first), 3)
            with sqlite3.connect(db) as con:
                self.assertEqual(con.execute("SELECT COUNT(*) FROM samples").fetchone()[0], 12)
            with self.assertRaises(ValueError):
                advance(bars(), 1205*BAR_MS, path=db)
