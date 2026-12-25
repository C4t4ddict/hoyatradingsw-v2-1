"""Post-hoc 72-hour ceiling across all Phase 59 order candidates."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_router import OUT, STEP, HOUR, extra_frame, ms, market
from research.carry_signal_bound import curves, gain
from research.carry_venues import END


def extend(out, prior):
    original = pd.read_csv(prior)
    original["added_log"] = 0.
    original["added_count"] = 0
    early = pd.read_csv(OUT/"p56/journal.csv")
    times = original.start.map(ms).to_numpy()
    stops = original.end.map(ms).to_numpy()
    cache_month = None
    for r in early[early.phase == "Follow6"].sort_values("start").itertuples():
        t = ms(r.start)
        stop = t+6*HOUR
        instant = pd.Timestamp(t, unit="ms")
        month = instant.strftime("%Y-%m")
        if cache_month != month:
            end = min(END, int((instant.normalize().replace(day=1)+pd.offsets.MonthBegin()).value//10**6))
            btc = market("BTC", month, end)
            cache_month = month
        coin = r.short if r.long == "BTC" else r.long
        x, y = extra_frame(coin, t).loc[t:stop-1], btc.loc[t:stop-1]
        a, b = (y, x) if r.long == "BTC" else (x, y)
        for f in (a, b):
            np.testing.assert_array_equal(f.index, np.arange(t, stop, STEP))
        np.testing.assert_allclose([a.open.iloc[0], b.open.iloc[0]], [r.long_entry, r.short_entry])
        net, free = curves(a, b, False, r.long_entry, r.short_entry, r.bp)
        np.testing.assert_allclose(net[(ms(r.end)-t)//STEP]*r.qty_l*r.long_entry, r.net, atol=1e-7)
        mask = (original.period == r.period) & (original.bp == r.bp) & (times < stop) & (stops > t)
        for i in np.flatnonzero(mask):
            best, _ = gain(net, free, max(0, (times[i]-t)//STEP), (min(stops[i], stop)-t)//STEP)
            original.at[i, "added_log"] += np.log1p(.005*best)
            original.at[i, "added_count"] += 1
    original["ceiling"] = 100*np.expm1(np.log1p(original.bound/100)+original.added_log)
    original[["period", "bp", "start", "end", "bound", "added_count", "ceiling"]].to_csv(
        out/"ceiling.csv", index=False)
    print(original.groupby(["period", "bp"]).ceiling.agg(["size", "min", "median", "max"]))


def verify(out):
    actual = pd.read_csv(out/"windows.csv")
    limit = pd.read_csv(out/"ceiling.csv")
    x = actual[actual.phase != "38"].merge(limit, how="left", on=["period", "bp", "end"], validate="m:1")
    if len(x) != 10*(1094+89) or not (x.net_pct <= x.ceiling+1e-8).all():
        raise ValueError("coverage or ceiling mismatch")


if __name__ == "__main__":
    folder = Path("../Phase59")
    extend(folder, Path("../Phase54/bounds.csv"))
    verify(folder)
