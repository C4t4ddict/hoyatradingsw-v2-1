import sqlite3
import unittest
from research.forward_split import BAR, COINS, record, audit


def batch(t):
    return {c:[t,[[t,100,101,99.8,100]],None,False,0.] for c in COINS}


class ForwardTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)

    def test_duplicate_gap_and_tampering(self):
        record(self.db,batch(0))
        self.assertIsNone(record(self.db,batch(0)))
        with self.assertRaises(ValueError):
            record(self.db,batch(2*BAR))
        record(self.db,batch(BAR))
        self.assertEqual(audit(self.db),2)
        self.db.execute("UPDATE paper SET result='{}'")
        with self.assertRaises(ValueError):
            audit(self.db)

    def test_position_survives_checkpoint(self):
        first = batch(0)
        first["BTC"][2] = dict(side=1,entry=100,regime="up")
        self.assertEqual(record(self.db,first)["T10"]["open"],1)
        second = batch(BAR)
        second["BTC"][1][0][3] = 95
        self.assertEqual(record(self.db,second)["T10"]["trades"][0]["reason"],"stop")
        self.assertEqual(audit(self.db),2)
