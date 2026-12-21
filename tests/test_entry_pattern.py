import unittest
from research.entry_pattern import DAY,FIELDS,features,fit,screen


class PatternTest(unittest.TestCase):
    def test_asof_and_zero_variance(self):
        row = dict.fromkeys(FIELDS,1)
        row.update(end=20,reason="stop",net_bp=-3)
        sample = [row]*99+[dict(row,end=21),dict(row,reason="end"),dict(row,end=-190*DAY)]
        self.assertIsNone(fit(sample,21))
        model = fit(sample+[row],21)
        self.assertAlmostEqual(model.predict([1]*6),-3)

    def test_signed_features(self):
        order = dict(side=-1,net_bps=2,atr=.003,funding=.0002,move=.02,benchmark=.01)
        self.assertEqual(features(order)[1:],(-2.,-100.,30.,-100.,-1))

    def test_warmup_and_negative_edge(self):
        order = dict(side=1,net_bps=2,atr=.003,funding=.0002,move=.02,benchmark=.01)
        feeds = dict(BTC=[[1,[],order,False,0]])
        sample = dict.fromkeys(FIELDS,0)
        model = fit([dict(sample,end=0,reason="stop",net_bp=-1)]*100,1)
        self.assertIsNone(screen(feeds,model,[])["BTC"][0][2])
        self.assertEqual(screen(feeds,None,[])["BTC"][0][2],order)

    def test_archive_timestamp_and_settled_trade(self):
        from unittest.mock import patch
        from research.entry_pattern import screened
        order = dict(side=1,net_bps=2,atr=.003,funding=.0002,move=.02,benchmark=.01,
                     entry=100,regime="up",activation=10)
        feeds = dict(BTC=[[0,[[300000.,100,100,99.99,100]],order,False,0]])
        with patch("research.entry_pattern.months",return_value=[(0,"test","3Y",0,feeds)]):
            out = next(screened())
            self.assertEqual(out[-1][0]["start"],300000.)
