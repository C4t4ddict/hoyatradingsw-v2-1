"""Read-only Binance monitor. Compute current signals at each five-minute boundary."""
import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import numpy as np
import requests

from research.carry_feed import funding_frame
from research.carry_scan import DAY, STEP, ranked
from research.regime_journal import stamp

FUTURE = "https://fapi.binance.com/fapi/v1/"
SPOT = "https://api.binance.com/api/v3/"


def public(base, resource, **params):
    response = requests.get(base+resource, params=params, timeout=12)
    response.raise_for_status()
    return response.json()


def server_bar():
    return int(public(FUTURE, "time")["serverTime"])//STEP*STEP


def universe():
    spot = {x["symbol"] for x in public(SPOT, "exchangeInfo")["symbols"]
            if x["status"] == "TRADING" and x["quoteAsset"] == "USDT"}
    futures = {x["symbol"] for x in public(FUTURE, "exchangeInfo")["symbols"]
               if x["contractType"] == "PERPETUAL" and x["status"] == "TRADING"
               and x.get("underlyingType") == "COIN"}
    volumes = {x["symbol"][:-4]: float(x["quoteVolume"])
               for x in public(FUTURE, "ticker/24hr") if x["symbol"] in spot & futures
               and not x["symbol"][0].isdigit() and float(x["quoteVolume"]) >= 10_000_000}
    return sorted(volumes, key=volumes.get, reverse=True)[:20]


def live_row(c, t):
    args = dict(symbol=c+"USDT", interval="5m", endTime=t+STEP-1)
    spot = public(SPOT, "klines", limit=290, **args)
    perp = public(FUTURE, "klines", limit=2, **args)
    if ([int(x[0]) for x in spot] != list(range(t-289*STEP, t+STEP, STEP))
            or [int(x[0]) for x in perp] != [t-STEP, t]):
        raise ValueError("misaligned candles")
    rates = public(FUTURE, "fundingRate", symbol=c+"USDT", startTime=t-31*DAY,
                   endTime=t+STEP-1, limit=1000)
    mark = public(FUTURE, "markPriceKlines", limit=1, **args)
    if not rates or int(mark[-1][0]) != t:
        raise ValueError("missing settlement or mark")
    return make_row(c, t, spot, perp, rates, mark[-1])


def make_row(c, t, spot, perp, rates, mark):
    values = [(int(x["fundingTime"]), float(x["fundingRate"])) for x in rates]
    features = funding_frame(values, np.array([t]), c).iloc[0].to_dict()
    closes = np.array([float(x[4]) for x in spot[:-1]])
    return SimpleNamespace(**features, basis=float(perp[-2][4])/closes[-1]-1,
                           vol=np.diff(np.log(closes)).std(ddof=1)*np.sqrt(288),
                           liquid=sum(float(x[7]) for x in spot[-289:-1]) >= 10_000_000,
                           so=float(spot[-1][1]), fo=float(perp[-1][1]),
                           s=float(spot[-1][4]), f=float(perp[-1][4]), high=float(mark[2]))


def collect(t, coins, required=(), asof=None):
    rows, rejected = {}, []
    with ThreadPoolExecutor(5) as pool:
        jobs = {c: pool.submit(live_row, c, t) for c in sorted(set(coins) | set(required))}
        for c, job in jobs.items():
            try:
                rows[c] = job.result()
            except (ValueError, KeyError, IndexError, requests.RequestException) as exc:
                if c in required:
                    raise RuntimeError(f"missing holding {c}") from exc
                rejected.append(c)
    if not rows or server_bar() != (t if asof is None else asof):
        raise RuntimeError("empty or stale snapshot")
    return rows, rejected


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    last = None
    while True:
        t = server_bar()
        if t != last:
            rows, missing = collect(t, universe())
            print(json.dumps(dict(bar=stamp(t), received=len(rows), rejected=missing,
                                  ranked=ranked(rows, t, .001))), flush=True)
            last = t
        if not args.watch:
            break
        time.sleep(15)


if __name__ == "__main__":
    main()
