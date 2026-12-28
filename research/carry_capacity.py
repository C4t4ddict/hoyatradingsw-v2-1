"""Ex-post necessary turnover for flat-to-flat 72h futures cycles. No signals."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_feed import FUT, funding, prices, STEP
from research.carry_perp_universe import manifest
from research.carry_venues import PERIODS, parts
from research.carry_replay import OUT
from research.universe72 import DAY, MONTHS, epoch
from research.regime_journal import stamp

CAPS = (.1, 1, 10, 100)


def required_nav(day):
    return 3000*1.05**(day//3)*(.97 if day % 3 else 1.)


def ceiling(low, high, payments, volume):
    if not np.isfinite([low, high, payments, volume]).all() or not 0 < low <= high or min(payments, volume) < 0:
        raise ValueError("invalid window")
    return volume*max(0., (high-low)/(high+low)+payments/(2*low)-.001)


def blocks(period, start, stop):
    names = manifest()
    for i, m in enumerate(MONTHS):
        begin = max(start, epoch(m))
        end = min(stop, epoch(MONTHS[i+1])) if i+1 < len(MONTHS) else stop
        if begin >= end:
            continue
        idx = np.arange(begin, end, STEP)
        for coin in names[m]:
            raw = pd.concat([prices(FUT/f"{coin}-{d}-bars.zip", False) for d in parts(m)])
            x = raw.reindex(idx)
            f = funding(coin, m, idx)
            good = (np.isfinite(x).all(axis=1) & (x.open > 0) & (x.close > 0)
                    & (x.volume >= 0) & f.fresh & np.isfinite(f.rate))
            daily = pd.DataFrame(dict(low=np.minimum(x.open, x.close), high=np.maximum(x.open, x.close),
                                      payments=f.rate.abs()*x.open, volume=x.volume, good=good))
            grouped = daily.groupby((idx-start)//DAY).agg(dict(low="min", high="max", payments="sum",
                                                               volume="sum", good="sum"))
            for day, row in grouped.iterrows():
                yield dict(period=period, month=m, coin=coin, day=int(day), **row.to_dict())


def capacity(frame):
    if frame.good.sum() != 20*3*DAY//STEP:
        return np.nan
    g = frame.groupby(["month", "coin"]).agg(dict(low="min", high="max", payments="sum", volume="sum"))
    return sum(ceiling(*r) for r in g.itertuples(index=False, name=None))


def compare(out):
    raw = pd.read_csv(out/"blocks.csv")
    records = []
    for period, start, stop in PERIODS:
        days = (stop-start)//DAY
        group = raw[raw.period == period].groupby("day")
        observed = {}
        for phase in ("38", "Repeat"):
            src = OUT/("p38" if phase == "38" else "p60")
            d = pd.read_csv(src/"daily.csv", dtype={"phase": str})
            d = d[(d.period == period) & (d.phase == phase) & (d.bp == 20)]
            if list(d.end) != [stamp(start+i*DAY) for i in range(1, days+1)]:
                raise ValueError("daily calendar")
            v = np.r_[3000., d.nav]
            observed[phase] = (v[3:]/v[:-3]-1)*100
        for i in range(days-2):
            cap = capacity(pd.concat([group.get_group(k) for k in range(i, i+3)]))
            profit = required_nav(i)*.05
            records.append(dict(period=period, day=i, start=stamp(start+i*DAY), end=stamp(start+(i+3)*DAY),
                                aligned=i % 3 == 0, required_usdt=profit, ceiling_usdt=cap,
                                needed_pct=100*profit/cap if cap != 0 else np.inf,
                                phase38_pct=observed["38"][i], repeat_pct=observed["Repeat"][i]))
    df = pd.DataFrame(records)
    df.to_csv(out/"windows.csv", index=False)
    for key, g in df.groupby(["period", "aligned"]):
        print(key, len(g), g.needed_pct.describe(), [int((g.needed_pct > c).sum()) for c in CAPS])
        print(g.nlargest(1, "needed_pct").to_string(index=False))


def centered(x, rates):
    """Flat book: signed quantity sums to zero, so subtract a common reference."""
    low = x[["open", "close"]].min(axis=1)
    high = x[["open", "close"]].max(axis=1)
    qty = x.volume/low
    ordered = x.open.sort_values()
    ref = ordered[qty.loc[ordered.index].cumsum() >= qty.sum()/2].iloc[0]
    edge = (np.maximum(high-ref, ref-low)-.001*low).clip(lower=0)
    # A funded position requires both earlier entry and subsequent exit capacity.
    held = np.minimum(qty.cumsum(), qty[::-1].cumsum()[::-1])
    return (qty*edge).sum(), (rates.abs()*x.open*held).sum()


def month_check(out):
    # Last complete month of the three-year run. Allow positions across 72h boundaries.
    month = MONTHS[35]
    begin, end = epoch(month), epoch(MONTHS[36])
    day = (begin-PERIODS[0][1])//DAY
    needed = required_nav(day)*(.97*1.05**((end-begin)//(3*DAY))-1)
    idx = np.arange(begin, end, STEP)
    records = []
    for coin in manifest()[month]:
        x = prices(FUT/f"{coin}-{month}-bars.zip", False)
        f = funding(coin, month, idx)
        if (not np.array_equal(x.index, idx) or not f.fresh.all() or not np.isfinite(f.rate).all()
                or not np.isfinite(x).all().all() or (x.volume < 0).any() or (x[["open", "close"]] <= 0).any().any()):
            raise ValueError(coin)
        edge, funded = centered(x, f.rate)
        records.append((month, coin, x.volume.sum(), edge, funded))
    detail = pd.DataFrame(records, columns=["month", "coin", "volume", "price_cap", "funding_cap"])
    detail.to_csv(out/"month.csv", index=False)
    bound = detail.price_cap.sum()+detail.funding_cap.sum()
    print(month, needed, bound, needed/bound*100)


if __name__ == "__main__":
    folder = Path("../Phase61")
    folder.mkdir(exist_ok=True)
    pd.DataFrame(row for p in PERIODS for row in blocks(*p)).to_csv(folder/"blocks.csv", index=False)
    compare(folder)
    month_check(folder)
