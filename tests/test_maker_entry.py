import unittest
from unittest.mock import Mock, patch
from maker_entry import crossed, limit_price, post_only
from range_worker import paper


class Maker(unittest.TestCase):
    def setUp(self):
        self.ex = Mock()
        self.ex.price_to_precision.side_effect = lambda _, x: str(x)
        self.p = dict(side=1, entry=99.98, expires=900000, maker=True, qty=1,
                      stop=99, target=103)

    def test_cross_and_expire(self):
        for side in (1, -1):
            price = limit_price(100, side)
            order = dict(self.p, entry=price, side=side)
            self.assertFalse(crossed(order, price, price))
            self.assertTrue(crossed(order, 101, 99))
        state = dict(cash=1000, pending=self.p)
        self.assertEqual(paper(state, 900000, dict(regime="range"), 99, 3), "cancel")
        self.assertIsNone(state["pending"])

    @patch("maker_entry.time.time", return_value=1)
    def test_partial_cancel(self, clock):
        self.ex.request.side_effect = [dict(status="PARTIALLY_FILLED"), {},
                                       dict(status="CANCELED", executedQty=".4")]
        fill = post_only(self.ex, "s", "p", self.p, "1", "id")
        self.assertEqual(fill["executedQty"], ".4")
        calls = self.ex.request.call_args_list
        self.assertEqual(calls[0].args[-1]["timeInForce"], "GTX")
        self.assertEqual([x.args[2] for x in calls], ["POST", "DELETE", "GET"])

    @patch("maker_entry.time.time", return_value=1)
    def test_unknown_write(self, clock):
        self.ex.request.side_effect = [TimeoutError(), TimeoutError(), dict(status="NEW")]
        with self.assertRaises(RuntimeError):
            post_only(self.ex, "s", "p", self.p, "1", "id")

    def test_fill_then_stop(self):
        state = dict(cash=1000, pending=self.p)
        self.assertEqual(paper(state, 100, dict(regime="range", bar=0), 98, 3), "exit")
        self.assertAlmostEqual(state["cash"], 1000+98-99.98-.0002*99.98-.098)
