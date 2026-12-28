"""Offline monthly inventory capacity for additional contracts beyond the core."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_broad_archive import DEST, MONTH, START, candidates
from research.carry_inventory import OUT, PERIODS, generate
from research.universe72 import DAY, history

HOUR = DAY//24
INDEX = np.arange(START, START+31*DAY, HOUR)


def load_hours(c, daily):
    x = pd.read_csv(DEST/f"{c}USDT-1h-{MONTH}.zip").set_index("open_time", verify_integrity=True)
    if not np.array_equal(x.index, INDEX[-len(x):]):
        raise ValueError(("invalid listing calendar", c))
    x = x[["open", "low", "high", "close", "quote_volume"]]
    if (not np.isfinite(x).all().all() or (x.low <= 0).any() or (x.quote_volume < 0).any()
            or (x.low > x[["open", "close"]].min(axis=1)).any()
            or (x.high < x[["open", "close"]].max(axis=1)).any()):
        raise ValueError(c)
    x = x.reindex(INDEX, fill_value=0.)
    actual = x.quote_volume.to_numpy().reshape(31, 24).sum(axis=1)
    expected = [daily.get(t, (0,))[0] for t in INDEX[::24]]
    np.testing.assert_allclose(actual, expected, rtol=1e-5, atol=1., err_msg=c)
    f = pd.read_csv(DEST/f"{c}USDT-fundingRate-{MONTH}.zip")
    t = f.calc_time.to_numpy()//HOUR*HOUR
    active = x.index[x.quote_volume > 0]
    if (not len(t) or not np.isin(t, INDEX).all() or (np.diff(t) <= 0).any()
            or (np.diff(t) > 8*HOUR).any() or t[0]-active[0] > 8*HOUR
            or active[-1]-t[-1] > 8*HOUR or (f.calc_time % HOUR > 60000).any()
            or not np.isfinite(f.last_funding_rate).all()):
        raise ValueError(("funding calendar", c))
    x["payment"] = 0.
    x.loc[t, "payment"] = x.loc[t, "open"]*f.last_funding_rate.to_numpy()
    return x


def inventory_cap(low, high, qty, payment, close, a, b):
    """Absolute deviation bound with two virtual trades for carried inventory."""
    opening = min(qty[:a].sum(), qty[a:].sum())
    closing = min(qty[:b].sum(), qty[b:].sum())
    initial = close[a-1] if a else 0.
    paid = payment[a:b].cumsum()
    weights = np.r_[opening, qty[a:b], closing]
    mid = np.r_[initial, (low[a:b]+high[a:b])/2-paid, close[b-1]-paid[-1]]
    order = mid.argsort()
    w = weights[order].cumsum()
    ref = mid[order[np.searchsorted(w, w[-1]/2)]]
    return (weights@abs(mid-ref) + qty[a:b]@((high[a:b]-low[a:b])/2)
            + .0015*opening*initial)


def extra():
    daily = history()
    for coin in candidates():
        x = load_hours(coin, daily[coin])
        qty = (x.quote_volume/x.low.where(x.low > 0)).fillna(0.).to_numpy()
        for day in range(29):
            a = day*24
            cap = inventory_cap(x.low.values, x.high.values, qty, x.payment.values,
                                x.close.values, a, a+72)
            yield dict(coin=coin, august_day=day+1, cap=cap)


def combine(core, details):
    df = core.copy()
    df["august_day"] = np.arange(1, 30)
    df["additional"] = details.groupby("august_day").cap.sum().reindex(df.august_day).values
    df["room"] = (.05-df.opening-1.05*df.closing)*df.floor-df.turnover_gain
    df["needed_pct"] = 100*df.room.clip(lower=0)/df.additional
    for pct in (.1, 1, 10, 100):
        df[f"upper_{pct}"] = 100*((1+df.opening+(df.turnover_gain+df.additional*pct/100)
                                  /df.floor)/(1-df.closing)-1)
    # Stronger conditional diagnostic if the core also starts and ends August flat.
    initial = df.opening.where(df.august_day != 1, 0.)
    final = df.closing.where(df.august_day != 29, 0.)
    df["monthly_flat_100"] = 100*((1+initial+(df.turnover_gain+df.additional)
                                  /df.floor)/(1-final)-1)
    return df


if __name__ == "__main__":
    out = Path("../Phase63")
    out.mkdir(exist_ok=True)
    details = pd.DataFrame(extra())
    details.to_csv(out/"extra.csv", index=False)
    coverage = pd.read_csv(OUT/"p38/coverage.csv")
    spots = coverage[coverage.status == "loaded"].groupby("month").coin.apply(list).to_dict()
    core = pd.DataFrame(r for r in generate(*PERIODS[0], spots) if r["spot"] and r["start"].startswith("2026-08"))
    if len(core) != 29 or core.gaps.ne("").any() or (core.closing >= 1).any():
        raise ValueError("incomplete core")
    result = combine(core, details)
    result.to_csv(out/"windows.csv", index=False)
    print(result.filter(regex="august_day|needed_pct|upper").round(4).to_string(index=False))
