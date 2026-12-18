import unittest
from research.scale_out import start, update


class Split(unittest.TestCase):
    def test_partial_then_stop(self):
        for side in (-1,1):
            p=start(dict(entry=100,side=side,regime="range"),"BTC","S3",1000,0)
            end=100+side*1.5
            bar=(1,[[1,100,max(100,end),min(100,end),end]],None,False,.01)
            self.assertIsNone(update(p,bar))
            self.assertEqual(p["left"],.5)
            done=update(p,(2,[[2,100,102,98,100]],None,False,0))
            self.assertEqual(done["reason"],"stop")
            self.assertAlmostEqual(done["pnl"],0)
            self.assertAlmostEqual(done["legs"][0]["funding"],0)
            self.assertEqual(p["left"],0)

    def test_multi_and_protect(self):
        p=start(dict(entry=100,side=1,regime="up"),"BTC","Protect",1000,0)
        update(p,(1,[[1,100,103,100,103]],None,False,0))
        self.assertEqual(p["left"],.25)
        r=update(p,(2,[[2,102,102,99,100]],None,False,0))
        self.assertEqual(r["reason"],"protect")
        self.assertAlmostEqual(r["roi"],3.75)
