"""Compare signed quantity in first 10s and 300s from actual taker trades."""
from io import BytesIO

import numpy as np
import pandas as pd
import requests

from research.carry_replay import OUT

DATE = "2024-07-01"
COINS = ("BTC", "ETH", "XRP", "SOL", "DOGE", "ADA")
BASE = "https://data.binance.vision/data/futures/um/daily/aggTrades"
START = int(pd.Timestamp(DATE, tz="UTC").timestamp()*1000)
QUARTER = 900000


def compare(parts):
    totals = {s: np.zeros((96, 2)) for s in (10, 300)}
    for chunk in parts:
        t = chunk.transact_time.to_numpy()-START
        q = chunk.quantity.to_numpy()
        if (t < 0).any() or (t >= 96*QUARTER).any() or not np.isfinite(q).all() or (q <= 0).any():
            raise ValueError("invalid trade")
        if chunk.is_buyer_maker.dtype != bool:
            raise ValueError("unknown direction")
        signed = np.where(chunk.is_buyer_maker, -q, q)
        for s, values in totals.items():
            take = t % QUARTER < s*1000
            for i, vector in enumerate((q, signed)):
                values[:, i] += np.bincount(t[take]//QUARTER, vector[take], minlength=96)
    out = pd.DataFrame({"time_ms": START+np.arange(96)*QUARTER})
    for s, (volume, signed) in [(s, a.T) for s, a in totals.items()]:
        out[f"volume{s}"] = volume
        out[f"oi{s}"] = signed/np.where(volume > 0, volume, np.nan)
    return out


def fetch():
    dest = OUT/"p45"
    dest.mkdir(exist_ok=True)
    for c in COINS:
        path = dest/f"{c}-sample.csv"
        if path.exists():
            continue
        url = f"{BASE}/{c}USDT/{c}USDT-aggTrades-{DATE}.zip"
        res = requests.get(url, timeout=90)
        res.raise_for_status()
        chunks = pd.read_csv(BytesIO(res.content), compression="zip", chunksize=100000,
                             usecols=["quantity", "transact_time", "is_buyer_maker"])
        sample = compare(chunks)
        sample.insert(0, "coin", c)
        sample.to_csv(path, index=False)
        print(c, len(res.content), sample.oi10.count(), flush=True)


if __name__ == "__main__":
    fetch()
