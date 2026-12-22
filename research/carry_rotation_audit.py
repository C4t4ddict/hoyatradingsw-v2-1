"""Reconcile paired trades and NAV for the baseline and rolling scan studies."""
from pathlib import Path
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from research.carry_replay import OUT

KEY = ["period", "phase", "bp"]


def same(a, b):
    np.testing.assert_allclose(a, b, atol=1e-7, rtol=0, equal_nan=False)


def reconcile(g, s, daily):
    fee = s.bp/20000
    entry = .0002 if s.phase == 26 else fee
    if s.phase in (38, 39, 40):
        entry = np.where(g.kind == "basis", fee, .0002)
    same(g.cost, g.qty*((g.spot_open+g.spot_exit+g.perp_exit)*fee+g.perp_open*entry))
    same(g.gross, g.qty*(g.spot_exit-g.spot_open+g.perp_open-g.perp_exit))
    same(g.net, g.gross+g.funding-g.cost)
    same(g.cash, 3000+g.net.cumsum())
    same(g.net.sum()/30, s.ret)
    same(daily.nav.iloc[-1], g.cash.iloc[-1])
    same([len(g), g.reason.eq("stop").sum(), g.cost.sum()], [s.trades, s.stops, s.cost])
    if not s.safe or s.halted or not (g.buffer_pct > 0).all() or s.dd > 3 or g.worst_pct.min() < -.15:
        raise ValueError("risk check failed")
    price = g.perp_open if s.phase == 26 else g[["spot_open", "perp_open"]].max(axis=1)
    if (g.qty*price >
            g.before*np.where(g.probe, .01, .02)+1e-7).any():
        raise ValueError("entry cap")
    for _, part in g.groupby("coin"):
        for previous, following in zip(part.itertuples(), part.iloc[1:].itertuples()):
            gap = datetime.fromisoformat(following.start) - datetime.fromisoformat(previous.end)
            if gap < timedelta(hours=72 if previous.pause else 0):
                raise ValueError("pause")


def audit(dest):
    dest.mkdir(exist_ok=True, parents=True)
    def read(name):
        return pd.concat([pd.read_csv(OUT/f/(name+".csv"))
                          for f in ("ref37", "rotation")], ignore_index=True)
    j, d, s = map(read, ("journal", "daily", "summary"))
    s["stop_pct"] = s.stops*100/s.trades.replace(0, np.nan)
    summary, days = s.set_index(KEY, drop=False), d.groupby(KEY)
    for key, g in j.groupby(KEY):
        reconcile(g, summary.loc[key], days.get_group(key))
    if set(summary.index) != set(j.groupby(KEY).groups) or len(s) != 12:
        raise ValueError("missing scenario")
    ref = j[j.phase == 23]
    j["same_signal"] = j.set_index(["period", "coin", "start"]).index.isin(
        ref.set_index(["period", "coin", "start"]).index)
    j["new_coin"] = ~j.set_index(["period", "coin"]).index.isin(ref.set_index(["period", "coin"]).index)
    switches = pd.read_csv(OUT/"rotation/switches.csv")
    for row in switches.itertuples():
        g = j[(j.period == row.period) & (j.phase == row.phase) & (j.bp == row.bp)]
        sold = g[(g.coin == row.outgoing) & (g.end == row.end) & (g.reason == "rotate")]
        bought = g[(g.coin == row.incoming) & (g.start == row.checked)]
        if len(sold) != 1 or len(bought) != int(row.status == "filled") or row.advantage <= 0:
            raise ValueError("switch mismatch")
    for name, frame in dict(journal=j, daily=d, summary=s, switches=switches,
                            coverage=pd.read_csv(OUT/"rotation/coverage.csv")).items():
        frame.to_csv(dest/(name+".csv"), index=False, encoding="utf-8-sig")
    print(j.groupby(KEY).agg(trades=("coin", "size"), coins=("coin", "nunique"),
                             matches=("same_signal", "sum"), novel=("new_coin", "sum")))


if __name__ == "__main__":
    import sys
    audit(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT/"audit37")
