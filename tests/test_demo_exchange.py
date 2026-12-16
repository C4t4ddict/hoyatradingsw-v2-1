import unittest
from range_signal import BAR
from unittest.mock import Mock, patch
from demo_exchange import connect_demo, DemoExchange
from range_worker import paper, exit_reason
from range_live import live


class Demo(unittest.TestCase):
    @patch.dict("os.environ", {}, clear=True)
    def test_no_keys(self):
        with self.assertRaises(PermissionError):
            connect_demo()

    @patch.dict("os.environ", HOYA_DEMO_ENABLED="true", BINANCE_DEMO_KEY="dummy", BINANCE_DEMO_SECRET="dummy")
    @patch.object(DemoExchange, "load_markets")
    @patch("range_live.time.time", return_value=1)
    def test_roundtrip(self, clock, markets):
        ex = connect_demo()
        with self.assertRaises(PermissionError):
            ex.fetch("https://fapi.binance.com/fapi/v1/time")
        self.assertTrue(all("demo-fapi." in url for url in ex.urls["api"].values()))
        ex.amount_to_precision = lambda symbol, q: str(q)
        ex.price_to_precision = lambda symbol, p: str(p)
        ex.market = lambda symbol: {"limits":{"cost":{"min":5},"amount":{"min":.001}}}
        flat = [dict(positionSide="BOTH",positionAmt="0",marginType="isolated",leverage=3,isAutoAddMargin="false")]
        wallet = [dict(asset="USDT",balance="1000",availableBalance="1000")]
        s = dict(side=1,close=100,atr=.2,mid=101,bar=0,regime="range")
        s.update(bar=0, entry_funding=0., history=[
            [(j-96)*BAR, 100, max(100, s["mid"]), min(100, s["mid"]), s["mid"], 1]
            for j in range(96)])
        state, sim = {}, {"cash":1000}
        self.assertEqual(paper(sim,1000,s,100,3),"enter")
        ex.request = Mock(side_effect=[flat,[],wallet,[],dict(status="FILLED",executedQty=sim["position"]["qty"],avgPrice=100),
                                      dict(algoId=1,algoStatus="NEW"),dict(algoId=2,algoStatus="NEW"),
                                      flat,[dict(algoId=1)],wallet,{}])
        self.assertEqual(live(ex,state,1000,s,100,3,Mock(),exit_reason),"enter")
        self.assertEqual(float(state["position"]["qty"]),sim["position"]["qty"])
        self.assertEqual(live(ex,state,2000,s,101,3,Mock(),exit_reason),"exit")
        self.assertEqual(ex.request.call_args.args[2],"DELETE")
        self.assertIsNone(state["position"])
