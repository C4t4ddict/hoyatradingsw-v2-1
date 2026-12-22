from unittest import TestCase
from unittest.mock import patch

from research.carry_limit import LimitBook, fill
from research.carry_rank import HOUR
from tests.test_carry_rank import bar


def market(**kw):
    return dict(dict(status="ready", depth=100000, opening=100, high=100.1,
                     hedge=100.08, buy=3000), **kw)


class LimitTests(TestCase):
    def test_touch_and_queue(self):
        self.assertEqual(fill(market(high=100*1.0002), 60, .02), "price")
        self.assertEqual(fill(market(), 60, .05), "queue")
        self.assertEqual(fill(market(), 60, .02), "filled")
        self.assertEqual(fill(market(depth=2000), 60, .02), "thin")

    def test_missing(self):
        for key in ["stale", "missing", "gap"]:
            self.assertEqual(fill(dict(status=key), 60, .02), key)

    @patch("research.carry_limit.snapshot", return_value=market())
    @patch("research.carry_limit.signals", return_value={HOUR: ["A"]})
    def test_delayed_hedge(self, *_):
        b = LimitBook(26)
        b.step(HOUR, {"A": bar(rate=.01)}, {"A"})
        r = b.log[0]
        self.assertAlmostEqual(r["funding"], 0)
        self.assertAlmostEqual(r["cost"], r["qty"]*(.001*300.08+.0002*100.02))
        self.assertAlmostEqual(r["gross"], -.06*r["qty"])

    @patch("research.carry_limit.snapshot", return_value=market())
    @patch("research.carry_limit.signals", return_value={HOUR: ["A"]})
    def test_lock(self, *_):
        b = LimitBook(26)
        b.halted = True
        b.enter(HOUR, {"A": bar()})
        self.assertFalse(b.positions)
