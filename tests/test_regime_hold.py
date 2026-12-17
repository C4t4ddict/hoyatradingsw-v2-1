import unittest
from unittest.mock import patch

from compound_sizing import COST, target_price
from maker_entry import MAKER_COST
from range_signal import BAR, regime_entry
from range_worker import exit_reason
from research.regime_replay import simulate


class Regimes(unittest.TestCase):
    def test_trend_pullback_range_and_shock(self):
        for side, regime in [(1, "up"), (-1, "down")]:
            closes = [100]*13 + [100+2*side, 100+side, 100+2*side]
            s = dict(side=0, history=[[0]*4+[c] for c in closes], regime=regime)
            self.assertEqual(regime_entry(s)["side"], side)
            s["history"][-1][4] = 100
            self.assertEqual(regime_entry(s)["side"], 0)
            self.assertEqual(regime_entry(dict(side=side, regime="range"))["side"], side)
            self.assertEqual(regime_entry(dict(side=side, regime="shock"))["side"], 0)

    def test_target_includes_costs_and_funding(self):
        for side in (1, -1):
            for lev in (3, 4, 5):
                for pct in (5, 10):
                    ratio = target_price(100, side, lev, pct, .0004)/100
                    net = (ratio-1)*side-MAKER_COST-COST*ratio-.0004
                    self.assertAlmostEqual(100*lev*net, pct)

    def test_hold(self):
        p = dict(side=1, target_pct=10, stop=99, target=104, reversal=False, opened=0)
        self.assertIsNone(exit_reason(p, 102, dict(regime="down"), 20*BAR))
        self.assertEqual(exit_reason(p, 102, dict(regime="shock"), 20*BAR), "shock")
        self.assertEqual(exit_reason(p, 98, dict(regime="down"), BAR), "stop")
        p["reversal"] = True
        self.assertEqual(exit_reason(p, 102, dict(regime="down"), BAR), "reversal")

    @patch("research.regime_replay.plan")
    def test_no_entry_bar_profit(self, mock):
        mock.return_value = dict(entry=99.98, side=1, qty=1, stop=99, target=104,
                                 margin=33, target_pct=10, reversal=False)
        rows = [[i*BAR, 100, 100, 100, 100, 1] for i in range(97)]
        data = dict(klines=rows, fundingRate=[[96*BAR, .0001]])
        self.assertEqual(simulate(data)["trades"], [])
        rows[-1][2:4] = [105, 99.5]
        self.assertEqual(simulate(data)["trades"][0]["reason"], "end")
        rows[-1][3] = 98
        self.assertEqual(simulate(data)["trades"][0]["reason"], "stop")

    def test_paper_funding_once(self):
        from range_worker import paper
        pos = dict(entry=100, qty=1, side=1, target_pct=10, leverage=3, reversal=False,
                   stop=99, target=104, opened=1, next_funding=100, funding=0., maker=True)
        state = dict(cash=1000, position=pos)
        s = dict(regime="up", bar=0, next_funding=10000, entry_funding=.001)
        for now in [101, 102]:
            self.assertEqual(paper(state, now, s, 100, 3), "hold")
        self.assertAlmostEqual(pos["funding"], .1)
        self.assertEqual(paper(state, 103, s, pos["target"], 3), "exit")
        self.assertAlmostEqual(state["cash"], 1000+10/3)

    def test_trail_both_directions_and_restart(self):
        import json
        from range_worker import paper
        for side in (1,-1):
            p = dict(side=side, target_pct=10, stop=100-side, target=target_price(100,side,3,10),
                     entry=100, qty=1, maker=True, opened=0, reversal=False, trail_gap=.5,
                     leverage=3, funding=0.)
            state = dict(position=p,cash=1000)
            s = dict(regime="range",bar=0)
            for i,roi in enumerate([10,10.2,13,12.8]):
                x = target_price(100,side,3,roi)
                self.assertEqual(paper(state, i+1, s, x, 3), "hold")
                state = json.loads(json.dumps(state))
            self.assertAlmostEqual(state["position"]["floor_roi"],12.5)
            self.assertEqual(paper(state, 5, s, target_price(100,side,3,12.5), 3), "exit")
            self.assertEqual(state["trade"]["reason"],"trail")
            self.assertAlmostEqual(state["cash"],1000+12.5/3)

    def test_trail_floor_and_shock(self):
        p = dict(side=1,entry=100,leverage=3,qty=1,target_pct=10,trail_gap=.5,
                 stop=99,opened=0,reversal=False)
        s = dict(regime="up")
        self.assertIsNone(exit_reason(p,target_price(100,1,3,10),s,1))
        self.assertEqual(exit_reason(p,104,dict(regime="shock"),2),"shock")
        self.assertEqual(exit_reason(p,103,s,3),"trail")
