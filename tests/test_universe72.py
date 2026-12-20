import unittest
from research.universe72 import choose, rotate, DAY


class UniverseTest(unittest.TestCase):
    def test_closed_days_only(self):
        data = {k:{-j*DAY:(10_000_000*v,1/v) for j in range(1,31)}
                for k,v in zip("ABC",[1,2,3])}
        data["A"][0] = (10**12,100)
        del data["C"][-DAY]
        self.assertEqual(choose(data,0),["B","A"])
        self.assertEqual(rotate(data,"ABC",0,1),["A"])

    def test_delisting(self):
        self.assertFalse(choose({"X":{}},0))
        self.assertFalse(rotate({"X":{}},"X",0))
