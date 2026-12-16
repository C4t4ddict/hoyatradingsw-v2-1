import tempfile
import unittest
from pathlib import Path

from runtime_data import RuntimeStore
from paper_live import paper_regime


class Funding(unittest.TestCase):
    def test_as_of(self):
        with tempfile.TemporaryDirectory() as folder:
            store = RuntimeStore(Path(folder) / "test.db")
            with store.connection() as db:
                db.executemany("INSERT INTO funding VALUES(?,?,?)",
                               [("BTC/USDT:USDT", 1, .001), ("BTC/USDT:USDT", 10, .002)])
            self.assertEqual(store.funding_at(9), (1, .001))
            self.assertEqual(store.funding_at(50000000), (None, None))
            bars = {"BTC/USDT": [[0, 0, 0, 0, 100, 1]] * 80}
            self.assertEqual(paper_regime(bars, None)["funding"], "unknown")
            self.assertEqual(paper_regime(bars, store.funding_at(9)[1])["funding"], "overheated")
