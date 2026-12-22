"""Align public bars. Missing rows cannot create trades or value an open position."""
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from research.archive14 import ROOT as FUT
from research.carry_archive import MARK, SPOT, parts
from research.market72 import END
from research.universe72 import DAY, epoch

STEP = 300000


def prices(path, spot):
    df = pd.read_csv(path, header=None if spot else 0, usecols=[0, 1, 4, 7])
    df.columns = ["t", "open", "close", "volume"]
    if df.t.min() > 10**14:
        df.t //= 1000
    return df.set_index("t", verify_integrity=True)


def highs(coin, month):
    frames = [pd.read_csv(MARK/f"{coin}USDT-5m-{d}.zip", usecols=[0, 2]) for d in parts(month)]
    raw = pd.concat(frames)
    raw.columns = ["t", "high"]
    result = raw.set_index("t", verify_integrity=True).high
    for path in MARK.glob(f"{coin}USDT-1m-{month}-*.zip"):
        minute = pd.read_csv(path, usecols=[0, 2])
        minute.columns = ["t", "high"]
        if minute.t.duplicated().any() or (minute.t % 60000 != 0).any():
            raise ValueError(path)
        grouped = minute.groupby(minute.t // STEP * STEP).high
        result = result.combine_first(grouped.max()[grouped.count() == 5])
    return result


def funding(coin, month, idx):
    prior = datetime.fromtimestamp((epoch(month)-DAY)/1000, timezone.utc).strftime("%Y-%m")
    rows = []
    for m in (prior, month):
        if m == "2026-12":
            data = json.loads((FUT/f"{coin}-dec.json").read_text())
            rows.extend((r["fundingTime"], float(r["fundingRate"])) for r in data)
        else:
            rows.extend(pd.read_csv(FUT/f"{coin}-{m}-fees.zip", usecols=[0, 2]).values)
    return funding_frame(rows, idx, coin)


def funding_frame(rows, idx, coin):
    times, rates = np.array(sorted(rows, key=lambda row: row[0])).T
    times = times.astype(np.int64) // STEP * STEP
    if not np.isfinite(rates).all() or (np.diff(times) <= 0).any():
        raise ValueError(coin)
    # Settlement in the current bar is excluded from all entry scores.
    sums = np.r_[0., rates.cumsum()]
    j = times.searchsorted(idx)
    gap = np.r_[0, (np.diff(times) > 12*3600000).cumsum()]
    valid = (j > 0) & (idx-times[j-1] <= 12*3600000)
    out = pd.DataFrame(index=idx)
    for d in (7, 14, 30):
        a = times.searchsorted(idx-d*DAY)
        left = np.minimum(a, len(times)-1)
        good = valid & (a < j) & (times[left] <= idx-d*DAY+12*3600000) & (gap[j-1] == gap[left])
        out[f"v{d}"] = np.where(good, sums[j]-sums[a], np.nan)
    day = times.searchsorted(idx-DAY)
    week = times.searchsorted(idx-7*DAY)
    positives = np.r_[0, (rates > 0).cumsum()]
    out["positive"] = (positives[j]-positives[week])/np.maximum(j-week, 1)
    out["v1"] = sums[j]-sums[day]
    out["latest"] = rates[np.maximum(j-1, 0)]
    out["accel"] = rates[np.maximum(j-1, 0)]-rates[np.maximum(j-2, 0)]
    out["settled"] = np.isin(idx, times)
    out["rate"] = pd.Series(rates, index=times).reindex(idx, fill_value=0.)
    out["fresh"] = valid
    return out


def feed(coin, month, end):
    idx = np.arange(epoch(month), min(end, END), STEP)
    spot = pd.concat([prices(SPOT/f"{coin}USDT-5m-{d}.zip", True) for d in parts(month)]).reindex(idx)
    perp = pd.concat([prices(FUT/f"{coin}-{d}-bars.zip", False) for d in parts(month)]).reindex(idx)
    x = funding(coin, month, idx)
    x["so"], x["fo"], x["s"], x["f"] = spot.open, perp.open, spot.close, perp.close
    x["high"] = highs(coin, month).reindex(idx)
    x["basis"] = (x.f/x.s-1).shift()
    x["flow"] = spot.volume.rolling(12).sum().shift() / (spot.volume.rolling(288).sum().shift()/24)
    x["vol"] = np.log(spot.close).diff().rolling(288).std().shift()*np.sqrt(288)
    x["liquid"] = spot.volume.rolling(288).sum().shift() >= 10_000_000
    closed = x.s.shift()
    window = closed.rolling(288)
    x["mean"] = window.mean()
    x["z"] = (closed-x["mean"])/window.std().replace(0, np.nan)
    x["turn"] = closed/closed.shift(3)-1
    return x
