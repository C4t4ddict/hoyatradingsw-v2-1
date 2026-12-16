import unittest
from unittest.mock import Mock, patch
from protected_execution import from_paper


class Protection(unittest.TestCase):
    def setUp(self):
        self.ex = Mock(id="binance")
        self.order = dict(status="pending", risk={"allowed": True}, symbol="BTC/USDT",
                          side="buy", notional=100, order_id="x")

    def test_preview(self):
        self.assertTrue(from_paper(self.ex, self.order, 100, 98, 104)["dry_run"])
        self.assertFalse(self.ex.mock_calls)

    @patch.dict("os.environ", DRY_RUN="false")
    @patch("protected_execution.get_live_control_store")
    def test_oco(self, controls):
        controls.return_value.authorize_order.return_value = {"allowed": True}
        ex = self.ex
        ex.market.return_value = dict(spot=True, base="BTC", id="BTCUSDT")
        ex.fetch_open_orders.return_value = []
        ex.fetch_balance.return_value = {"free":{"USDT":200}}
        ex.fetch_ticker.return_value = {"last":100}
        ex.amount_to_precision.side_effect = lambda _, q: str(q)
        ex.create_order.return_value = {"filled":1, "fees":[dict(currency="BTC", cost=.001)]}
        ex.request.return_value = {"orders":[1,2]}
        from_paper(ex, self.order, 100, 98, 104, dry_run=False)
        self.assertEqual(ex.request.call_args.args[-1]["quantity"], "0.999")
        ex.request.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            from_paper(ex, self.order, 100, 98, 104, dry_run=False)
        self.assertEqual(ex.create_order.call_args.args[2], "sell")
