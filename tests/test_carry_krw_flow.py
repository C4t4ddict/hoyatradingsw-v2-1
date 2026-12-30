import unittest

import numpy as np
import pandas as pd

from research.carry_krw_feed import decode
from research.carry_krw_flow import diagnostic, COINS, HOUR, STEP, available, hourly, orders, shocks


def market():
    return {c: pd.DataFrame(dict(open=100., close=100., volume=1.),
                            index=np.arange(26)*HOUR) for c in COINS}


class KrwFlowTests(unittest.TestCase):
    def test_delay_volume_and_future_invariance(self):
        k, u = market(), market()
        k["XRP"].loc[24*HOUR, ["volume", "close"]] = [3., 101.]
        t = 25*HOUR+STEP
        e = shocks(k, u, "KRW")[t]
        self.assertEqual(e["KRW_ratio"], 3.)
        self.assertEqual(orders(e, "KRWTrend")[0][1:], ("XRP", "BTC"))
        self.assertEqual(orders(e, "KRWFade")[0][1:], ("BTC", "XRP"))
        k["XRP"].loc[25*HOUR, "close"] = 500.
        self.assertEqual(shocks(k, u, "KRW")[t], e)
        self.assertFalse(shocks(k, u, "USD"))
        u["XRP"].loc[0, "volume"] = np.nan
        self.assertFalse(shocks(k, u, "KRW"))

    def test_common_move_and_negative_gap(self):
        k, u = market(), market()
        for c in COINS:
            k[c].loc[24*HOUR, ["volume", "close"]] = [4., 101.]
        self.assertFalse(shocks(k, u, "KRW"))
        u["ETH"].loc[24*HOUR, "close"] = 102.
        e = shocks(k, u, "KRW")[25*HOUR+STEP]
        self.assertEqual(orders(e, "KRWTrend")[0][1:], ("BTC", "ETH"))

    def test_venue_metadata_and_late_updates(self):
        item = dict(market="KRW-BTC", unit=60, timestamp=HOUR+10,
                    candle_date_time_utc="1970-01-01T00:00:00",
                    opening_price=1., trade_price=2., candle_acc_trade_price=3.)
        f = decode([item], "BTC", HOUR).set_index("t")
        self.assertEqual(available(f).close.iloc[0], 2.)
        f["updated"] = HOUR+STEP
        self.assertTrue(available(f).close.isna().all())
        with self.assertRaises(ValueError):
            decode([item, item], "BTC", HOUR)
        with self.assertRaises(ValueError):
            decode([item], "ETH", HOUR)

    def test_hour_requires_twelve_complete_bars(self):
        f = pd.DataFrame(dict(open=1., close=np.arange(1, 25), fresh=True, volume=1.),
                         index=np.arange(24)*STEP)
        f.loc[15*STEP, "fresh"] = False
        x = hourly(f)
        self.assertEqual(x.loc[0, "close"], 12.)
        self.assertEqual(x.loc[0, "volume"], 12.)
        self.assertTrue(x.loc[HOUR].isna().all())

    def test_response_starts_at_delayed_open(self):
        signals = pd.DataFrame([dict(period="test", venue="KRW", coin="ETH",
                                     start="1970-01-01 09:05", move=-.01)])
        prices = {c: pd.DataFrame(dict(open=100., close=100.), index=np.arange(49)*STEP)
                  for c in COINS}
        prices["ETH"].loc[12*STEP, "close"] = 99.
        prices["ETH"].loc[48*STEP, "close"] = 102.
        np.testing.assert_allclose(diagnostic(signals, prices).mean_bp, [100., -200.])
