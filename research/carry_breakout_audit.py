"""Check signal direction, entry time and filter opportunity costs."""
from pathlib import Path

import pandas as pd

from research.carry_breakout import DEST, MODES
from research.carry_divergence_audit import audit


def passes(g, mode):
    volume = g.multiple >= 2
    return {"Base": g.delta.ne(0), "Volume": volume, "Hold": g.hold,
            "Both": volume & g.hold, "Fade": g.back}[mode]


def check(g, r):
    entry = pd.to_datetime(g.start)
    minutes = (pd.to_datetime(g.end)-entry).dt.total_seconds()/60
    if not (entry.dt.minute.eq(15) & minutes.between(5, 480)).all():
        raise ValueError("entry or duration")
    if not minutes[g.reason == "timeout"].eq(480).all():
        raise ValueError("timeout")
    long = (g.delta > 0) ^ (r.phase == "Fade")
    if not g.leader.eq(g.long.where(long, g.short)).all():
        raise ValueError("wrong breakout side")
    if not (passes(g, r.phase) & g.delta.abs().ge(.001-1e-12) & ~(g.hold & g.back)).all():
        raise ValueError("filter")
    if r.halted and g.iloc[-1].reason != "lock":
        raise ValueError("missing halt")


def excluded(journal):
    rows = []
    for (period, bp), g in journal[journal.phase == "Base"].groupby(["period", "bp"]):
        for mode in ("Volume", "Hold", "Both"):
            removed = g.loc[~passes(g, mode)]
            rows.append(dict(period=period, bp=bp, mode=mode, base=len(g), removed=len(removed),
                             wins=removed.net.gt(0).sum(), losses=removed.net.lt(0).sum(),
                             missed=removed.net.clip(lower=0).sum(),
                             avoided=-removed.net.clip(upper=0).sum(), net=removed.net.sum()))
    return pd.DataFrame(rows)


def run(out):
    audit(out, DEST, MODES, check)
    data = excluded(pd.read_csv(out/"journal.csv"))
    data.to_csv(out/"excluded.csv", encoding="utf-8-sig", index=False)
    print(data[data.bp == 20].round(3).to_string(index=False))


if __name__ == "__main__":
    import sys
    run(Path(sys.argv[1]))
