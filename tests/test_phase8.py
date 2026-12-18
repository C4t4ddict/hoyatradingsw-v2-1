import unittest
from unittest.mock import patch

from entry_confirmation import screen
from research.phase8 import screened, summarize, ledger
from research.phase7 import simulate
from timeframe_entry import BAR, HISTORY, forecast


class Phase8(unittest.TestCase):
    def setUp(self):
        self.rows = [[i*BAR,100,103,99,100,1] for i in range(HISTORY)]

    def test_path_symmetry(self):
        long = forecast(self.rows,1)
        short = forecast(self.rows,-1)
        self.assertTrue(long["path_ok"])
        self.assertFalse(short["path_ok"])
        self.assertEqual(long["mae"], short["mfe"])
        self.assertAlmostEqual(long["mfe"],.03)

    @patch("entry_confirmation.requests.get")
    def test_stage_selection(self, get):
        get.return_value.json.return_value = self.rows
        s = dict(history=self.rows[-96:],side=1,bar=HISTORY*BAR,entry_funding=0.)
        self.assertEqual(screen(s,stage="trend")["side"],1)
        get.assert_called_once()
        self.assertEqual(get.call_args.kwargs["params"]["endTime"],HISTORY*BAR-1)
        self.assertEqual(screen(s)["side"],0)

    def test_filters_leave_exits_and_funding(self):
        b = [(0,[],{"side":1},True,.001)]
        d = {0:dict(trend_ok=True, confirmed=True, allowed=False)}
        self.assertEqual(screened(b,d,"Confirm"),b)
        self.assertEqual(screened(b,d,"P8"),[(0,[],None,True,.001)])

    def test_idle_and_trade_audit(self):
        order = dict(entry=100, side=1, regime="up")
        bars = [(0,[[0,101,101,100,100]],order,False,0),
                (BAR,[[BAR,100,101,98,99]],order,False,0),
                (2*BAR,[[2*BAR,99,99,99,99]],None,False,0)]
        audit,curve = [],[]
        stats,_ = simulate(bars,3,0,.5,curve=curve,audit=audit)
        trades = ledger("BTC","P8",audit)
        self.assertEqual(curve,[1000,997.5,997.5])
        self.assertEqual(len(audit),2)
        self.assertAlmostEqual(trades[0]["pnl"],-2.5)
        self.assertEqual(stats["stops"],1)

    def test_combined_drawdown(self):
        result = summarize("ALL","P8",[3000,3300,2970],[],0,3000)
        self.assertAlmostEqual(result["dd"],10)
        self.assertIsNone(result["freq"])
