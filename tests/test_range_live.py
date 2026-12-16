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
