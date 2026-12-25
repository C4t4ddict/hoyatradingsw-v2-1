"""Ex-post funding diagnostic. Never import this as an order signal."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_feed import STEP, funding
from research.carry_replay import OUT, END, MONTHS, RECENT, epoch, stamp
from research.universe72 import DAY


def hindsight(rates, both=False):
    """Perfect knowledge at settlement, frictionless resizing, four equal shorts."""
    if rates.ndim != 2 or not np.isfinite(rates).all():
        raise ValueError("funding matrix")
    available = np.abs(rates) if both else np.maximum(0., rates)
    return .02*np.sort(available, axis=1)[:, -4:].sum(axis=1)


def windows(values):
    v = np.asarray(values, dtype=float)
    if v.ndim != 1 or len(v) < 4 or not np.isfinite(v).all() or v.min() <= 0:
        raise ValueError("invalid daily NAV")
    return (v[3:]/v[:-3]-1)*100


def run(dest):
    root = OUT/"p38"
    coverage = pd.read_csv(root/"coverage.csv")
    if coverage.duplicated(["month", "coin"]).any():
        raise ValueError("duplicate instrument")
    daily = pd.read_csv(root/"daily.csv")
    reference = pd.read_csv(root/"summary.csv")
    results = []
    for period, months, start, end in [
        ("3Y", MONTHS[:36], epoch(MONTHS[0]), epoch(MONTHS[36])),
        ("91D", MONTHS[36:], RECENT, END),
    ]:
        matrix = []
        for month in months:
            coins = coverage[(coverage.month == month) & (coverage.status == "loaded")].coin
            nxt = MONTHS.index(month)+1
            until = min(epoch(MONTHS[nxt]), end) if nxt < len(MONTHS) else end
            idx = np.arange(max(start, epoch(month)), until, STEP)
            rates = np.column_stack([funding(c, month, idx).rate for c in coins])
            matrix.append(np.column_stack([hindsight(rates), hindsight(rates, True)]))
        returns = np.vstack(matrix)
        dates = [stamp(t) for t in range(start, end+1, DAY)]
        rows = daily[(daily.period == period) & (daily.phase == 38) & (daily.bp == 20)]
        if rows.end.tolist() != dates[1:] or len(returns) != (end-start)//STEP:
            raise ValueError("missing or misaligned observations")
        nav = np.r_[3000., rows.nav]
        actual = windows(nav)
        ref = reference[reference.period == period].iloc[0]
        np.testing.assert_allclose([actual.max(), len(actual), (actual >= 5).sum()],
                                   [ref.best72, ref.windows, ref.hits])
        ideal = np.cumprod(1+returns, axis=0)[DAY//STEP-1::DAY//STEP]
        results.append(pd.DataFrame(dict(
            period=period, start=dates[:-3], end=dates[3:], phase38_pct=actual,
            positive_only_pct=windows(np.r_[1., ideal[:, 0]]),
            either_direction_pct=windows(np.r_[1., ideal[:, 1]]))))
    dest.mkdir(exist_ok=True, parents=True)
    out = pd.concat(results, ignore_index=True)
    out.to_csv(dest/"windows.csv", index=False, encoding="utf-8-sig")
    stats = []
    for period, g in out.groupby("period"):
        for name in out.columns[3:]:
            r = g[name]
            stats.append(dict(period=period, model=name, count=len(r), hits=int((r >= 5).sum()),
                              minimum=r.min(), median=r.median(), maximum=r.max(),
                              peak_end=g.loc[r.idxmax(), "end"]))
    frame = pd.DataFrame(stats)
    frame.to_csv(dest/"summary.csv", index=False, encoding="utf-8-sig")
    print(frame.to_string(index=False))


if __name__ == "__main__":
    import sys
    run(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT/"p41")
