"""Prior-day price range and turnover screens. Future outcomes are diagnostic only."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_range_bound import DAY, PERIODS, first_session, universe
from research.carry_replay import OUT

DEST = OUT/"p56"


def score(v, r):
    avg = v.rolling(29).mean().shift(2)
    base = r.rolling(29).mean().shift(2)
    valid = (v.rolling(30).min().shift() > 0) & (v.rolling(30).mean().shift() >= 1e7) & (base > 0)
    volume, width = (v.shift()/avg).where(valid), (r.shift()/base).where(valid)
    return dict(Volume=volume, Range=width, Compression=volume/width.clip(lower=.5))


def scan(out):
    h, _ = universe()
    times = np.arange(PERIODS[0][1]-30*DAY, PERIODS[-1][2], DAY)
    coins = sorted(set(h)-{"BTC"})
    v, r = [pd.DataFrame({c: {t: x[i] for t, x in h[c].items()} for c in coins}).reindex(times)
            for i in (0, 1)]
    scores = score(v, r)
    signals, diagnostics = [], []
    for period, start, stop in PERIODS:
        for t in range(first_session(start), stop, DAY):
            today = pd.DataFrame({k: a.loc[t] for k, a in scores.items()}).dropna()
            subset = today[(today.Volume >= 3) & (today.Range <= 1.5)]
            if not subset.empty:
                c = subset.Compression.idxmax()
                signals.append(dict(period=period, t=t, coin=c, **today.loc[c].to_dict()))
            outcomes = r.loc[t].where(v.loc[t] > 0)
            for label in ("All", *scores):
                selected = today.index if label == "All" else today[label].nlargest(4).index
                values = outcomes.loc[selected]
                diagnostics.append(dict(period=period, t=t, mode=label, count=len(values),
                                        missing=values.isna().sum(), hits=(values >= .20).sum(),
                                        names="" if label == "All" else "|".join(selected)))
    out.mkdir(exist_ok=True, parents=True)
    pd.DataFrame(signals).to_csv(out/"signals.csv", index=False)
    d = pd.DataFrame(diagnostics)
    d.to_csv(out/"screen.csv", index=False)
    print(d.groupby(["period", "mode"])[["count", "hits", "missing"]].sum())
    print(pd.DataFrame(signals).groupby("period").size())


if __name__ == "__main__":
    scan(DEST)
