import unittest
from unittest.mock import Mock, patch

from range_live import connect, enter, live
from range_worker import exit_reason


class Live(unittest.TestCase):
    def setUp(self):
        self.ex = Mock()
        self.ex.market.return_value = {"limits": {"cost": {"min": 5}, "amount": {"min": .001}}}
        self.ex.amount_to_precision.return_value = "0.001"
        self.ex.price_to_precision.side_effect = lambda _, x: str(x)
        self.order = dict(side=1, entry=50000, stop=49500, target=51000, qty=.001)
        self.fill = dict(status="FILLED", executedQty=".001", avgPrice="50000")
        self.state = dict(last=100)
        self.save = Mock()

    @patch.dict("os.environ", {"DRY_RUN": "true"})
    def test_dry_run(self):
        with self.assertRaises(RuntimeError):
            connect()

    @patch("range_live.get_live_control_store")
    def test_permission(self, store):
        store.return_value.authorize_order.return_value = {"allowed": False}
        self.assertEqual(enter(self.ex, self.order, self.state, self.save), "blocked")
        self.ex.request.assert_not_called()

    @patch("range_live.get_live_control_store")
    def test_guards(self, store):
        store.return_value.authorize_order.return_value = {"allowed": True}
        self.ex.request.side_effect = [self.fill, dict(algoStatus="NEW", algoId=1), dict(algoStatus="NEW", algoId=2)]
        enter(self.ex, self.order, self.state, self.save)
        calls = [c.args[-1] for c in self.ex.request.call_args_list]
        self.assertEqual([c["type"] for c in calls], ["MARKET", "STOP_MARKET", "TAKE_PROFIT_MARKET"])
        self.assertTrue(all(c["reduceOnly"] == "true" for c in calls[1:]))
        self.assertFalse(self.state["intent"])

    @patch("range_live.get_live_control_store")
    def test_missing_stop_and_restart(self, store):
        store.return_value.authorize_order.return_value = {"allowed": True}
        self.ex.request.side_effect = [self.fill, TimeoutError(), {}]
        with self.assertRaises(TimeoutError):
            enter(self.ex, self.order, self.state, self.save)
        self.assertEqual(self.ex.request.call_args.args[-1]["reduceOnly"], "true")
        with self.assertRaises(RuntimeError):
            live(self.ex, self.state, 0, {}, 50000, 3, self.save, exit_reason)

    def test_shock_close(self):
        self.state["position"] = dict(self.order, guards=["1", "2"], opened=0)
        self.ex.request.side_effect = [[dict(positionSide="BOTH", positionAmt=".001", liquidationPrice="35000")],
                                       [dict(algoId=1), dict(algoId=2)], {}]
        result = live(self.ex, self.state, 1, dict(regime="shock"), 50000, 3, self.save, exit_reason)
        self.assertEqual(result, "closing")
        self.assertEqual(self.ex.request.call_args.args[-1]["side"], "SELL")

    @patch("range_live.get_live_control_store")
    @patch("range_live.post_only")
    def test_maker_partial_guards_and_fill_price(self, post, store):
        store.return_value.authorize_order.return_value = {"allowed": True}
        post.return_value = dict(status="CANCELED", executedQty=".0005", avgPrice="49999")
        self.ex.request.side_effect = [dict(algoStatus="NEW", algoId=1), dict(algoStatus="NEW", algoId=2)]
        order = dict(self.order, maker=True, target_pct=10, leverage=3, funding_reserve=.0001)
        self.assertEqual(enter(self.ex, order, self.state, self.save), "enter")
        p = self.state["position"]
        self.assertAlmostEqual(p["margin"], 49999*.0005/3)
        self.assertTrue(all(c.args[-1]["quantity"] == ".0005" for c in self.ex.request.call_args_list))
        self.assertGreater(p["target"], 49999*1.034)
        self.assertFalse(self.state["intent"])

    @patch("range_live.get_live_control_store")
    @patch("range_live.post_only", return_value=None)
    def test_maker_missed(self, post, store):
        store.return_value.authorize_order.return_value = {"allowed": True}
        self.assertEqual(enter(self.ex, dict(self.order, maker=True), self.state, self.save), "cancel")
        self.ex.request.assert_not_called()
        self.assertFalse(self.state["intent"])
        self.assertIsNone(self.state["position"])
