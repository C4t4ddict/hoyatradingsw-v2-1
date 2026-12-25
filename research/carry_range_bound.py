"""Price-only hindsight envelope on archived daily ranges. No order signals."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_range_fetch import PATH, START, HOUR
from research.carry_perp_universe import manifest
from research.carry_venues import PERIODS
from research.regime_journal import stamp
from research.universe72 import DAY, history


def final_day(rows):
    if [x[0] for x in rows] != list(range(START, START+15*HOUR, HOUR)):
        return None
    a = np.asarray(rows, dtype=float)
    if not np.isfinite(a).all() or (a[:, 1] < a[:, 2]).any() or (a[:, 2] <= 0).any():
        raise ValueError("invalid OHLC")
    return a[:, 3].sum(), a[:, 1].max()/a[:, 2].min()-1


def gain(ranges, size, fee):
    # Each side may separately choose its best prices; these choices can conflict.
    r = np.asarray(ranges, dtype=float)
    if not np.isfinite(r).all() or (r < 0).any():
        raise ValueError("invalid range")
    long = r-fee*(2+r)
    short = (r-fee*(2+r))/(1+r)
    return np.log1p(size*np.maximum(0., np.r_[long, short])).sum()


def distinct(ranges, size, fee):
    # Maximize the sum of log factors with disjoint long/short slots.
    r = np.asarray(ranges)
    long = np.log1p(size*np.maximum(0., r-fee*(2+r)))
    short = np.log1p(size*np.maximum(0., (r-fee*(2+r))/(1+r)))
    idx = np.argsort(long-short)
    return long[idx[-4:]].sum()+short[idx[:-4]].sum()


def first_session(t):
    return t+(-t)%DAY


def universe():
    h = history()
    records = []
    for c, d in h.items():
        path = PATH/(c+".json")
        last = final_day(json.loads(path.read_text())) if path.exists() else None
        if last is not None:
            d[START] = last
        days = sorted(t for t, (v, _) in d.items() if v > 0 and PERIODS[0][1] <= t <= START)
        records.append(dict(coin=c, first=stamp(days[0]) if days else "", last=stamp(days[-1]) if days else "",
                            positive_days=len(days), final_complete=last is not None,
                            prior_active=d.get(START-DAY, (0,))[0] > 0))
    return h, pd.DataFrame(records)


def run(out):
    out.mkdir(exist_ok=True, parents=True)
    h, coverage = universe()
    coverage.to_csv(out/"coverage.csv", index=False, encoding="utf-8-sig")
    print(coverage[["final_complete", "prior_active"]].value_counts())
    print("positive", (coverage.positive_days > 0).sum())
    names = sorted(h)
    monthly = manifest()
    dates = np.arange(PERIODS[0][1]-30*DAY, START+DAY, DAY)
    volumes = pd.DataFrame({c: {t: v for t, (v, _) in d.items()} for c, d in h.items()}).reindex(dates)
    prior = volumes.where(volumes > 0).rolling(30).mean().shift()
    sessions, windows = [], []
    for period, begin, stop in PERIODS:
        clock = np.arange(first_session(begin), stop, DAY)
        if len(clock)*DAY != stop-begin or clock[-1]+15*HOUR > stop:
            raise ValueError("partial session")
        by_day = {}
        for t in clock:
            m = pd.Timestamp(t, unit="ms").strftime("%Y-%m")
            liquid = set(prior.columns[prior.loc[t] >= 10_000_000])
            seen = {c for c in names if h[c].get(t, (0,))[0] > 0}
            for group, pool in (("Top20", set(monthly[m])), ("Liquid", liquid), ("Archive", set(names))):
                candidates = sorted(pool & seen, key=lambda c: (-h[c][t][1], c))
                chosen = candidates[:8]
                values = [h[c][t][1] for c in chosen]
                if len(chosen) < 8:
                    raise ValueError((t, group, "insufficient data"))
                row = dict(period=period, group=group, date=stamp(t), pool=len(pool),
                           observed=len(candidates), winners="|".join(chosen),
                           ranges="|".join(str(v) for v in values))
                for label, size, fee in (("small", .005, .001), ("full", .02, .001), ("free", .02, 0.)):
                    row[label] = gain(values[:4], size, fee)
                    row[label+"_unique"] = distinct(values, size, fee)
                sessions.append(row)
                by_day[t, group] = row
        for t in range(begin, stop-2*DAY, DAY):
            for group in ("Top20", "Liquid", "Archive"):
                trio = [by_day[first_session(t)+i*DAY, group] for i in range(3)]
                row = dict(period=period, group=group, start=stamp(t), end=stamp(t+3*DAY))
                for k in ("small", "full", "free", "small_unique", "full_unique", "free_unique"):
                    row[k] = 100*np.expm1(sum(x[k] for x in trio))
                windows.append(row)
    daily, w = pd.DataFrame(sessions), pd.DataFrame(windows)
    summary = []
    for (period, group), g in w.groupby(["period", "group"]):
        d = daily[(daily.period == period) & (daily.group == group)]
        for k in ("small", "full", "free", "small_unique", "full_unique", "free_unique"):
            x = g[k]
            summary.append(dict(period=period, group=group, mode=k, windows=len(x), hits=(x >= 5).sum(),
                                below=(x < 5).sum(), minimum=x.min(), median=x.median(), maximum=x.max(),
                                observed=d.observed.median(), fewest=d.observed.min()))
    s = pd.DataFrame(summary)
    for name, frame in dict(sessions=daily, windows=w, summary=s).items():
        frame.to_csv(out/(name+".csv"), index=False, encoding="utf-8-sig")
    print(s.round(4).to_string(index=False))


if __name__ == "__main__":
    import sys
    run(Path(sys.argv[1]))
