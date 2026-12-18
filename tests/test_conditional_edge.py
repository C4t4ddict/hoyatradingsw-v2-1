import unittest
from research.conditional_edge import estimate, filter_bars


class Edge(unittest.TestCase):
    def test_asof(self):
        s=dict(side=-1,regime="down")
        past=[dict(s,end=1,roi=-1,reason="stop")]*8
        for end,reason in [(2,"stop"),(3,"trail"),(1,"end"),(-100*86400000,"stop")]:
            x=estimate(past+[dict(s,end=end,reason=reason,roi=500)],2,s)
            self.assertEqual(x["samples"],8)
            self.assertEqual(x["expected_roi"],-1)
            self.assertFalse(x["allowed"])
        self.assertTrue(estimate(past[:7],2,s)["allowed"])

    def test_no_order_mutation(self):
        s=dict(side=1,regime="range")
        rows=[(2,[],s,True,1)]
        shadow=[dict(s,end=1,roi=-1,reason="stop")]*8
        filtered,checks=filter_bars(rows,shadow)
        self.assertEqual(filtered,[(2,[],None,True,1)])
        self.assertEqual(rows[0][2],s)
        self.assertEqual(len(checks),1)
