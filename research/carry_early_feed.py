"""Public 5-minute trade, mark and funding data for preselected sessions only."""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache
from io import BytesIO

import numpy as np
import pandas as pd
import requests

from research.carry_early import DEST
from research.carry_feed import FUT, MARK, STEP
from research.carry_pairs import HOUR
from research.futures_universe import API

BARS = DEST/"bars"


@lru_cache(32)
def archive(path, url, cols):
    if not path.exists():
        response = requests.get("https://data.binance.vision/data/futures/um/"+url, timeout=12)
        response.raise_for_status()
        path = BytesIO(response.content)
    return pd.read_csv(path, compression="zip", usecols=cols).to_numpy(dtype=float)


def rest(kind, symbol, t):
    params = dict(symbol=symbol, startTime=t, endTime=t+7*HOUR-1, limit=84)
    if kind != "fundingRate":
        params["interval"] = "5m"
    response = requests.get(API+kind, params=params, timeout=12)
    response.raise_for_status()
    return response.json()


def interval(data, t):
    rows = data[(data[:, 0] >= t) & (data[:, 0] < t+7*HOUR)]
    if not np.array_equal(rows[:, 0], t+np.arange(84)*STEP) or not np.isfinite(rows).all():
        raise ValueError("invalid bars")
    return rows[:, 1:]


def collect(item):
    coin, t = item
    target = BARS/f"{coin}-{t}.npz"
    if target.exists():
        return
    day = datetime.fromtimestamp(t/1000, timezone.utc).strftime("%Y-%m-%d")
    month = day[:7]
    part = day if month == "2026-12" else month
    symbol = coin+"USDT"
    try:
        blocks = []
        for kind, path, cols in (
                ("klines", FUT/f"{coin}-{part}-bars.zip", (0, 1, 4, 7)),
                ("markPriceKlines", MARK/f"{symbol}-5m-{part}.zip", (0, 2, 3))):
            url = f"daily/{kind}/{symbol}/5m/{symbol}-5m-{day}.zip"
            try:
                bars = interval(archive(path, url, cols), t)
            except (ValueError, requests.RequestException):
                bars = interval(np.asarray(rest(kind, symbol, t), dtype=float)[:, cols], t)
            blocks.append(bars)
        kind = "fundingRate"
        try:
            if month == "2026-12":
                funding = json.loads((FUT/f"{coin}-dec.json").read_text())
                fees = [(x["fundingTime"], x["fundingRate"]) for x in funding]
            else:
                url = f"monthly/{kind}/{symbol}/{symbol}-{kind}-{month}.zip"
                fees = archive(FUT/f"{coin}-{month}-fees.zip", url, (0, 2))
        except (FileNotFoundError, requests.RequestException):
            fees = [(x["fundingTime"], x["fundingRate"]) for x in rest(kind, symbol, t)]
        rates = {int(k-t)//STEP: float(v) for k, v in fees if t <= k < t+7*HOUR}
        if 0 not in rates:
            raise ValueError("missing midnight funding")
        np.savez_compressed(target, data=np.column_stack([*blocks, [rates.get(i, 0.) for i in range(84)]]))
    except (ValueError, requests.RequestException, IndexError) as exc:
        print(coin, day, kind, str(exc)[:100], flush=True)


if __name__ == "__main__":
    BARS.mkdir(exist_ok=True)
    jobs = [(coin, r.t) for r in pd.read_csv(DEST/"signals.csv", keep_default_na=False).itertuples()
            for coin in ("BTC", r.coin)]
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(collect, jobs))
    print(len(list(BARS.glob("*.npz"))), len(jobs))
