import unittest
from research.range_replay import hit, replay


class Replay(unittest.TestCase):
    def test_stop_first_and_gaps(self):
        self.assertEqual(hit(dict(side=1,stop=99,target=102),98,103,97),98)
        self.assertEqual(hit(dict(side=-1,stop=101,target=98),100,103,97),101)
        self.assertIsNone(hit(dict(side=1,stop=90,target=110),100,103,97))

    def test_missing(self):
        with self.assertRaises(ValueError):
            replay(dict(klines=[], fundingRate=[]))

    def test_entry_uses_prior_paths_and_known_funding_only(self):
        from unittest.mock import patch
        from range_signal import BAR
        rows = [[i*BAR, 100, 100.35, 100, 100.35, 1] for i in range(96)]
        data = dict(klines=rows+[[96*BAR, 100, 100, 98, 98, 1]],
                    fundingRate=[[96*BAR-1, 0], [96*BAR+1, .01]])
        s = dict(side=1, bar=96*BAR, mid=101, atr=.2, close=100, regime="range",
                 history=rows)
        with patch("research.range_replay.signal", return_value=s):
            self.assertEqual(replay(data)["count"], 1)
            self.assertEqual(replay(data, min_net_bps=16)["count"], 0)
            data["fundingRate"][0][1] = .001
            self.assertEqual(replay(data)["count"], 0)
