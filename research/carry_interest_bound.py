"""Ex-post conditional inventory certificate. Never used by trading signals."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_interest_archive import DATES, path
from research.carry_open_end import (DAY, OUT, PERIODS, START, alternatives, inputs, limits,
                                     required_nav, stamp, upper)

BEGIN = START+15*DAY
END = BEGIN+3*DAY
FLOOR = required_nav((BEGIN-PERIODS[0][1])//DAY)
HOUR = DAY//24


def quantity(frame, coin, boundary, bars):
    time = pd.to_datetime(frame.create_time, utc=True)
    end = pd.Timestamp(boundary, unit="ms", tz="UTC")
    lower = pd.Timestamp(boundary-HOUR, unit="ms", tz="UTC")
    selected = frame.loc[(time >= lower) & (time < end)]
    if selected.empty:
        return np.inf
    last = selected.loc[time.loc[selected.index].idxmax()]
    q, value = last.sum_open_interest, last.sum_open_interest_value
    if (last.symbol != coin+"USDT" or not np.isfinite([q, value]).all() or q <= 0
            or not .9*bars[:, 2].min() <= value/q <= 1.1*bars[:, 1].max()
            or bars[:, 2].min() <= 0):
        return np.inf
    return q+(bars[:, 4]/bars[:, 2]).sum()


def inventory(c, x, n, k):
    file = path(c, DATES[k])
    if c.startswith("spot:") or not file.exists():
        return np.inf
    b = (15+3*k)*n
    return quantity(pd.read_csv(file), c, (BEGIN, END)[k], x[b-n//24:b])


def reconstruct(proof, turnover=1., timing=False):
    a = proof.opening.nlargest(8).sum()
    b = proof.closing.nlargest(8).sum()
    t = proof.trade.sum() + (proof.payment_allowance.sum() if timing else 0.)
    if b >= 1 or turnover < 0 or min(a, b, t) < 0:
        raise ValueError("invalid contributions")
    return 100*(a+b+turnover*t)/(1-b)


def certificate(out):
    terms, records, sensitivity = [], [], []
    scales = (1, 2, 5, 10, 100, np.inf)
    for coin, x, n, _ in inputs():
        a, b = 15*n, 18*n
        initial = x[a-1, 3]
        opening, closing = limits(x, a, b, x[0, 2] > 0 and initial > 0)
        left, right = (inventory(coin, x, n, k) for k in range(2))
        # A trade before the payment can shift its adjusted price by at most
        # the absolute payment. This allowance applies to every traded unit.
        bars = x[a:b]
        q = bars[:, 4]/np.where(bars[:, 2] > 0, bars[:, 2], 1.)
        sensitivity.append(q@np.abs(bars[:, 5])/FLOOR)
        records.append(dict(coin=coin, start_limit=left, end_limit=right, initial=initial,
                            final=x[b-1, 3], start_old=opening, end_old=closing))
        terms.append([alternatives(x[a:b], initial, min(opening, left*scale),
                                   min(closing, right*scale), FLOOR) for scale in scales])
    names = [r["coin"] for r in records]
    if len(set(names)) != 544 or len(records) != 544:
        raise ValueError("changed universe")
    pd.DataFrame(records).to_csv(out/"inventory.csv", index=False)
    proof, results = [], []
    for scale, data in zip(scales, np.swapaxes(terms, 0, 1), strict=True):
        witness = []
        bound = upper(data, witness=witness)
        results.append(dict(scale=scale, floor=FLOOR, start=stamp(BEGIN), end=stamp(END), **bound))
        for c, (i, v, l, r), extra in zip(names, witness, sensitivity, strict=True):
            proof.append(dict(scale=scale, coin=c, reference=int(i), trade=v, opening=l,
                              closing=r, payment_allowance=extra))
    pd.DataFrame(proof).to_csv(out/"proof.csv", index=False)
    df = pd.DataFrame(results)
    df["relaxed_pct"] = [reconstruct(pd.DataFrame(proof).query("scale == @k"), 2, True)
                         for k in scales]
    for k, cap in zip(scales, df.target_cap_pct, strict=True):
        np.testing.assert_allclose(reconstruct(pd.DataFrame(proof).query("scale == @k")), cap)
    df.to_csv(out/"bounds.csv", index=False)
    print(df.to_string(index=False))


def controls(out):
    for name in ("daily", "summary", "journal"):
        data = []
        for root, mode in (("p38", "38"), ("p81", "Base4")):
            f = pd.read_csv(OUT/root/(name+".csv"), dtype={"phase": str})
            data.append(f[(f.phase == mode) & (f.bp == 20)])
        pd.concat(data).to_csv(out/(name+".csv"), index=False)
    daily = pd.read_csv(out/"daily.csv")
    summary = pd.read_csv(out/"summary.csv")
    windows = []
    for period, start, stop in PERIODS:
        for mode in ("38", "Base4"):
            d = daily[(daily.period == period) & (daily.phase == mode)]
            if list(d.end) != [stamp(t) for t in range(start+DAY, stop+1, DAY)]:
                raise ValueError("calendar")
            nav = np.r_[3000., d.nav]
            w = 100*(nav[3:]/nav[:-3]-1)
            r, = summary[(summary.period == period) & (summary.phase == mode)].itertuples()
            np.testing.assert_allclose([w.max(), (w >= 5).sum(), 100*(nav[-1]/3000-1)],
                                       [r.best72, r.hits, r.ret], atol=1e-8)
            windows.append(pd.DataFrame(dict(period=period, phase=mode,
                start=[stamp(start+i*DAY) for i in range(len(w))], end=d.end.iloc[2:].values,
                net_pct=w)))
    pd.concat(windows).to_csv(out/"windows.csv", index=False)


if __name__ == "__main__":
    folder = Path("../Phase82")
    folder.mkdir(exist_ok=True)
    controls(folder)
    certificate(folder)
