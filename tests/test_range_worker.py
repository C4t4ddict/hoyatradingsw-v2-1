import unittest
from range_signal import BAR
from range_worker import paper


class Worker(unittest.TestCase):
    def test_long_short_exit_and_no_repeat(self):
        for side in (1, -1):
            state = dict(cash=1000)
            s = dict(bar=0, side=side, regime="range", close=100, mid=100+side, atr=.2)
            s.update(bar=0, entry_funding=0., history=[
                [(j-96)*BAR, 100, max(100, s["mid"]), min(100, s["mid"]), s["mid"], 1]
                for j in range(96)])
            self.assertEqual(paper(state, 1, s, 100, 3), "enter")
            self.assertEqual(paper(state, 2, s, 100+side, 3), "exit")
            self.assertGreater(state["cash"], 1000)
            self.assertEqual(paper(state, 3, s, 100, 3), "hold")

    def test_shock(self):
        state = dict(cash=1000)
        s = dict(bar=0, side=1, regime="range", close=100, mid=101, atr=.2)
        s.update(bar=0, entry_funding=0., history=[
            [(j-96)*BAR, 100, max(100, s["mid"]), min(100, s["mid"]), s["mid"], 1]
            for j in range(96)])
        paper(state, 1, s, 100, 3)
        self.assertEqual(paper(state, 2, dict(s, regime="shock", entry_funding=None), 99.9, 3), "exit")
        self.assertEqual(state["losses"], 1)
