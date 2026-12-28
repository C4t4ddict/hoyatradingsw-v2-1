"""Offline turnover certificate allowing nonzero inventory at both endpoints."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_archive import SPOT
from research.carry_capacity import (DAY, FUT, MONTHS, OUT, PERIODS, STEP, epoch,
                                     funding, manifest, parts, required_nav, stamp)

LEG_LIMIT = .02475


def series(c, month, idx, spot):
    def read(d):
        path = SPOT/f"{c}USDT-5m-{d}.zip" if spot else FUT/f"{c}-{d}-bars.zip"
        f = pd.read_csv(path, header=None if spot else 0, usecols=[0, 1, 2, 3, 4, 7])
        f.columns = ["t", "open", "high", "low", "close", "volume"]
        if f.t.min() > 10**14:
            f.t //= 1000
        return f.set_index("t")

    frame = pd.concat([read(d) for d in parts(month)], verify_integrity=True).reindex(idx)
    frame["payment"] = 0.
    if not spot:
        rates = funding(c, month, idx)
        frame["payment"] = frame.open*rates.rate.where(rates.fresh)
    return frame.to_numpy()


def bounds(x, previous, held):
    op, hi, lo, close, volume, payment = x.T
    if (not np.isfinite(x).all() or (lo <= 0).any() or (volume < 0).any()
            or (lo > np.minimum(op, close)).any() or (hi < np.maximum(op, close)).any()
            or not np.isfinite(previous) or previous < 0):
        raise ValueError("missing or invalid bar")
    paid = payment.cumsum()
    adjusted = op-paid
    order = adjusted.argsort()
    ref = adjusted[order[np.searchsorted(volume[order].cumsum(), volume.sum()/2)]]
    err = np.maximum(abs(1-(ref+paid)/lo), abs(1-(ref+paid)/hi))
    start = abs(ref/previous-1)+.0015 if previous else 0.
    end = abs(1-(ref+paid[-1])/close[-1]) if held else 0.
    return volume@err, start, end


def certificate(items, floor):
    cash, opening, closing = np.array(items).T
    a = sum(sorted(opening)[-8:])*LEG_LIMIT
    b = sum(sorted(closing)[-8:])*LEG_LIMIT
    upper = ((1+a+cash.sum()/floor)/(1-b)-1)*100 if b < 1 else np.inf
    return dict(turnover_gain=cash.sum(), opening=a, closing=b, upper_pct=upper)


def generate(period, start, stop, spot_names):
    names = manifest()
    cache = {}
    for i in range((stop-start)//DAY-2):
        t = start+i*DAY
        end = t+3*DAY
        months = pd.date_range(pd.Timestamp(t, unit="ms").replace(day=1).normalize(),
                               pd.Timestamp(end-1, unit="ms"), freq="MS").strftime("%Y-%m").tolist()
        records, gaps = [], []
        for month in months:
            if month not in cache:
                pos = MONTHS.index(month)
                until = min(stop, epoch(MONTHS[pos+1])) if pos+1 < len(MONTHS) else stop
                idx = np.arange(epoch(month), until, STEP)
                cache[month] = {(c, spot): series(c, month, idx, spot) for spot in (False, True)
                                for c in (spot_names[month] if spot else names[month])}
        for key in set().union(*(cache[m] for m in months)):
            chunks = []
            prev = 0.
            last = False
            for month in months:
                if key not in cache[month]:
                    continue
                x = cache[month][key]
                left = max(0, (t-epoch(month))//STEP)
                right = (end-epoch(month))//STEP
                if month == months[0] and t > start:
                    prior = MONTHS[MONTHS.index(month)-1]
                    if left:
                        prev = x[left-1, 3]
                    elif key in cache[prior]:
                        prev = cache[prior][key][-1, 3]
                chunks.append(x[left:right])
                last = month == months[-1]
            try:
                terms = bounds(np.concatenate(chunks), prev, last)
            except ValueError:
                gaps.append(key)
                continue
            records.append((key[1], terms))
        for spot in (False, True):
            missing = [("spot:" if flag else "perp:")+coin for coin, flag in gaps if spot or not flag]
            values = {} if missing else certificate([v for is_spot, v in records if spot or not is_spot],
                                                     required_nav(i))
            yield dict(period=period, day=i, start=stamp(t), end=stamp(end), spot=spot,
                       floor=required_nav(i), gaps="|".join(missing), **values)
        cache = {m: v for m, v in cache.items() if m >= months[0]}


if __name__ == "__main__":
    out = Path("../Phase62")
    out.mkdir(exist_ok=True)
    coverage = pd.read_csv(OUT/"p38/coverage.csv")
    spots = coverage[coverage.status == "loaded"].groupby("month").coin.apply(list).to_dict()
    result = pd.DataFrame(r for p in PERIODS for r in generate(*p, spots))
    control = []
    for period, start, stop in PERIODS:
        ends = range(start+DAY, stop+1, DAY)
        sample = pd.DataFrame(dict(period=period, day=range(len(ends)-2),
                                   start=[stamp(t-3*DAY) for t in ends[2:]],
                                   end=[stamp(t) for t in ends[2:]]))
        for mode, src, col in (("38", "p38", "phase38_pct"), ("Repeat", "p60", "repeat_pct")):
            d = pd.read_csv(OUT/src/"daily.csv", dtype={"phase": str})
            d = d[(d.period == period) & (d.phase == mode) & (d.bp == 20)]
            if list(d.end) != list(map(stamp, ends)):
                raise ValueError("daily calendar")
            v = np.r_[3000., d.nav]
            sample[col] = (v[3:]/v[:-3]-1)*100
        control.append(sample)
    control = pd.concat(control)
    df = result.merge(control[["period", "day", "start", "end", "phase38_pct", "repeat_pct"]],
                      how="left", validate="many_to_one")
    if len(df) != 2366 or df[["phase38_pct", "repeat_pct"]].isna().any().any():
        raise ValueError("missing controls")
    df.to_csv(out/"windows.csv", index=False)
    for k, g in df.groupby(["period", "spot"]):
        print(k, len(g), g.upper_pct.isna().sum(), (g.upper_pct < 5).sum())
        print(g.nsmallest(1, "upper_pct").to_string(index=False))
