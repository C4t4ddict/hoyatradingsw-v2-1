"""Cache public Upbit hourly KRW candles only. No credentials or order routes."""
from time import sleep

import pandas as pd
import requests

from research.carry_pairs import HOUR
from research.carry_replay import OUT
from research.carry_venues import PERIODS

CACHE = OUT/"krw_hour"
COINS = ("BTC", "ETH", "XRP")
START, END = PERIODS[0][1], PERIODS[-1][2]


def decode(payload, coin, until):
    if not payload:
        raise ValueError("empty page")
    rows = []
    for item in payload:
        t = int(pd.Timestamp(item["candle_date_time_utc"], tz="UTC").timestamp()*1000)
        if (item["market"] != "KRW-"+coin or item["unit"] != 60 or t % HOUR
                or t >= until or item["timestamp"] < t):
            raise ValueError((coin, t, until, "invalid candle"))
        rows.append((t, item["opening_price"], item["trade_price"], item["candle_acc_trade_price"], item["timestamp"]))
        until = t
    return pd.DataFrame(rows, columns=["t", "open", "close", "volume", "updated"])


def fetch():
    CACHE.mkdir(parents=True, exist_ok=True)
    with requests.Session() as client:
        client.trust_env = False
        for coin in COINS:
            until = END
            pages = []
            while until > START:
                path = CACHE/f"{coin}-{until}.csv"
                if not path.exists():
                    params = dict(market="KRW-"+coin, count=200,
                                  to=pd.Timestamp(until, unit="ms").strftime("%Y-%m-%dT%H:%M:%SZ"))
                    for attempt in range(5):
                        sleep(.16 if not attempt else 2**attempt)
                        r = None
                        try:
                            r = client.get("https://api.upbit.com/v1/candles/minutes/60",
                                           params=params, timeout=12)
                            r.raise_for_status()
                            break
                        except requests.RequestException:
                            if attempt == 4 or (r is not None and r.status_code == 418):
                                raise
                    page = decode(r.json(), coin, until)
                    page.to_csv(path.with_suffix(".tmp"), index=False)
                    path.with_suffix(".tmp").replace(path)
                page = pd.read_csv(path)
                if not page.t.is_monotonic_decreasing or page.t.max() >= until:
                    raise ValueError("bad cached page")
                pages.append(page)
                until = int(page.t.min())
                if len(pages) % 10 == 0:
                    print(coin, len(pages), pd.Timestamp(until, unit="ms"), flush=True)
            all_rows = pd.concat(pages).set_index("t", verify_integrity=True).sort_index()
            all_rows.loc[START:].to_csv(CACHE/f"{coin}.csv")


if __name__ == "__main__":
    fetch()
