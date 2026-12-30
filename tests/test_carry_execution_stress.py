from collections import defaultdict, namedtuple
from types import SimpleNamespace
import unittest

from research.carry_execution_stress import Execution, STEP, prepare_for


def make_book(exit_at):
    b = Execution("Late3", 20)
    r = SimpleNamespace(long="A", short="B", strategy="test", size=.005, ratio=1.,
                        samples=12, raw=25., clipped=25.)
    entries = {(0, 20): [r]}
    exits = {(exit_at, 20, "test", 0, "A", "B"): "timeout"}
    signals = defaultdict(list)
    rows = {c: SimpleNamespace(open=2., close=2., low=2., high=2., fresh=True, rate=0.)
            for c in "AB"}
    prepare_for(entries, exits)([b], rows, signals, 0, 3*STEP)
    return b, rows, signals


class ExecutionTests(unittest.TestCase):
    def test_expired_before_fill(self):
        b, rows, signals = make_book(STEP)
        self.assertFalse(signals.get((0, b.signal, 20)))
        b.replay(STEP, rows, signals[STEP, b.signal, 20], [], {}, False)
        self.assertFalse(b.positions)
        self.assertEqual(b.decisions[0][-1], "expired")

    def test_delay_resizes_and_preserves_exit(self):
        b, rows, signals = make_book(2*STEP)
        b.probe.add("A")
        b.replay(STEP, rows, signals[STEP, b.signal, 20], [], {}, False)
        x, = b.log
        self.assertEqual(x["qty_l"], 3.75)
        self.assertEqual(x["reason"], "shadow_timeout")
        self.assertNotEqual(x["start"], x["signal_time"])
        self.assertTrue(x["pause"])

    def test_recheck_cooldown(self):
        b, rows, signals = make_book(2*STEP)
        b.resume["A"] = 3*STEP
        b.replay(STEP, rows, signals[STEP, b.signal, 20], [], {}, False)
        self.assertFalse(b.log)
        self.assertEqual(b.decisions[0][-1], "blocked")

    def test_stress_counts_all_orders_across_batches(self):
        ticket = namedtuple("Ticket", "outcome")
        b = Execution("Stress", 20)
        first = list(b.degrade([ticket("queue")]*4))
        other = list(b.degrade([ticket("filled")]*5+[ticket("price")]))
        self.assertEqual([r.outcome for r in first+other],
                         ["queue"]*4+["stress_miss"]+["filled"]*4+["price"])

    def test_reservation_and_no_reuse_of_miss(self):
        ticket = namedtuple("Ticket", "coin amount limit hedge high offset outcome")
        tickets = [ticket(c, 30., 1., 1., 1., .001, "filled") for c in "ABCD"]
        rows = {"spot:"+c: SimpleNamespace(open=1.) for c in "ABCD"}
        b = Execution("Stress", 20)
        b.ordinal = 4
        b.enter(rows, ([], list(b.degrade(tickets))), 0)
        self.assertEqual([p.short for p in b.positions], ["B", "C"])
        self.assertIn((0, "carry", "spot:D", "D", "blocked"), b.decisions)
        self.assertIn((0, "carry", "spot:A", "A", "stress_miss"), b.decisions)
