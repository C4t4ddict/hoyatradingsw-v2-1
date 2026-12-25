from unittest import TestCase

import pandas as pd

from research.carry_session import HOUR, feature, rank, sessions


def events(date):
    begin = pd.Timestamp(date, tz="UTC").value//1_000_000
    return {mode: ((t-begin)/HOUR, (signal-begin)/HOUR)
            for t, mode, signal in sessions(begin, begin+24*HOUR)}


class SessionTest(TestCase):
    def test_dst_and_delay(self):
        self.assertEqual(events("2024-03-08")["Open"], (15, 15))
        self.assertEqual(events("2024-03-11")["Open"], (14, 14))
        self.assertEqual(events("2024-03-11")["Close"], (19.5, 14))

    def test_excluded_days(self):
        for day in ("2025-01-09", "2026-07-03", "2024-11-29", "2025-03-08"):
            self.assertFalse(events(day))

    def test_completed_bars(self):
        h = pd.DataFrame(dict(volume=50000., open=100., close=100., fresh=True), index=range(295))
        h.loc[288:293, "volume"] *= 2
        h.loc[293, "close"] = 101
        h.loc[294, ["close", "volume"]] = 0
        x = feature(h)
        self.assertAlmostEqual(x.change.iloc[-1], .01)
        self.assertEqual(x.multiple.iloc[-1], 2)
        self.assertTrue(x.change.iloc[:-1].isna().all())
        h.loc[293, "fresh"] = False
        self.assertTrue(feature(h).change.isna().all())

    def test_both_legs(self):
        rows = {"a": (.004, 1.5), "b": (-.002, 1.49), "c": (-.0001, 3)}
        self.assertEqual(rank(rows, True), [])
        self.assertEqual(rank(rows, False), [(.006, "a", "b")])
