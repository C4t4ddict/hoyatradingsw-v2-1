import unittest
from research.shared_margin import initial, step, reject


class Shared(unittest.TestCase):
    def test_correlation_and_caps(self):
        a=dict(coin="BTC",side=1,margin=80,loss=3)
        b=dict(a,coin="ETH")
        prices=dict.fromkeys(["BTC","ETH"],list(range(1,98)))
        self.assertEqual(reject(a,[b],1000,prices),"correlation")
        self.assertIsNone(reject(a,[dict(b,side=-1)],1000,prices))
        self.assertEqual(reject(a,[dict(b,loss=5)],1000,prices),"risk")
        self.assertEqual(reject(a,[dict(b,margin=140)],1000,prices),"margin")

    def test_sync_and_unfilled_reservation(self):
        bar=(0,[[0,101,101,100,100]],dict(entry=100,side=1,regime="up"),False,0)
        batch=dict.fromkeys(["ETH","BTC"],bar)
        state=initial(batch)
        step(state,batch,"S3")
        self.assertEqual(state["orders"],1)
        self.assertEqual(state["positions"],{})
        with self.assertRaises(ValueError):
            step(state,batch,"S3")
