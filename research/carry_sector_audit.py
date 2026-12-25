"""Reconstruct peer medians and account-level shock concentration."""
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_divergence_audit import audit
from research.carry_liquidity_review import influence
from research.carry_sector import BASKETS, DEST, MODES


def check(g, r):
    entry = pd.to_datetime(g.start)
    utc = entry.dt.tz_localize("Asia/Seoul").dt.tz_convert("UTC")
    age = (pd.to_datetime(g.end)-entry).dt.total_seconds()/60
    if not ((utc.dt.hour % 4 == 0) & utc.dt.minute.eq(0) & age.between(5, 720)).all():
        raise ValueError("clock")
    if not age[g.reason == "timeout"].eq(720).all():
        raise ValueError("duration")
    if not (g.short.eq("BTC") & g.own.abs().le(.01) & g.lead.ge(.01)
            & (g.lead-g.own).ge(.005-1e-12)).all():
        raise ValueError("rotation")
    if r.phase == "Surge" and g.multiple.min() < 1.5:
        raise ValueError("volume")
    for x in g.itertuples():
        names = x.peers.split("|")
        moves = list(map(float, x.peer_moves.split("|")))
        turns = list(map(float, x.peer_turns.split("|")))
        if (set(names) & {"BTC", x.long} or len(set(names)) != len(names)
                or not len(names) == len(moves) == len(turns)):
            raise ValueError("self inclusion")
        if r.phase == "Theme":
            if len(names) < 2 or not any(set(names+[x.long]) <= b for b in BASKETS):
                raise ValueError("theme")
        elif len(names) != 3:
            raise ValueError("peer size")
        np.testing.assert_allclose([np.median(moves), np.median(turns), x.lead],
                                   [x.lead, x.multiple, x.score], atol=1e-12)


def empty_windows(g, end, days):
    # Half-open holding intervals. An exit exactly at window start does not count.
    starts = pd.date_range(end=end, periods=days+1, freq="D")[:-3]
    stops = starts + timedelta(days=3)
    opened = pd.to_datetime(g.start).sort_values()
    closed = pd.to_datetime(g.end).sort_values()
    counts = opened.searchsorted(stops, side="left")-closed.searchsorted(starts, side="right")
    return int((counts == 0).sum())


def diagnostics(j):
    rows = []
    for (period, phase, bp), g in j.groupby(["period", "phase", "bp"]):
        days = 1096 if period == "3Y" else 91
        end = pd.Timestamp("2026-09-01 09:00" if period == "3Y" else "2026-12-17 00:00")
        pauses = [(min(pd.Timestamp(t)+timedelta(hours=72), end)-pd.Timestamp(t)).total_seconds()/3600
                  for t in g.loc[g.pause, "end"]]
        rows.append(dict(period=period, phase=phase, bp=bp, cooldown_hours=sum(pauses),
                         cooldown_pct=100*sum(pauses)/(days*24), pauses=len(pauses),
                         empty72=empty_windows(g, end, days),
                         symbols=g.long.nunique(), **influence(g)))
    return pd.DataFrame(rows)


def run(out):
    audit(out, DEST, MODES, check)
    j = pd.read_csv(out/"journal.csv")
    stats = diagnostics(j)
    stats.to_csv(out/"diagnostics.csv", index=False, encoding="utf-8-sig")
    print(stats[stats.bp == 20].round(4).to_string(index=False))
    j.groupby(["period", "phase", "bp", "long"]).agg(
        trades=("net", "size"), net=("net", "sum"), cost=("cost", "sum")).to_csv(
        out/"coins.csv", encoding="utf-8-sig")


if __name__ == "__main__":
    import sys
    run(Path(sys.argv[1]))
