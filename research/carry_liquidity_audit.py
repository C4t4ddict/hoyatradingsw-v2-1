"""Cross-check the shock filter and match common entries for diagnostics only."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_divergence_audit import audit
from research.carry_liquidity import DEST, MODES


def check(g, r):
    entry = pd.to_datetime(g.start)
    utc = entry.dt.tz_localize("Asia/Seoul").dt.tz_convert("UTC")
    age = (pd.to_datetime(g.end)-entry).dt.total_seconds()/60
    if not ((utc.dt.hour % 4 == 0) & utc.dt.minute.eq(0) & age.between(5, 720)).all():
        raise ValueError("clock")
    if not age[g.reason == "timeout"].eq(720).all():
        raise ValueError("duration")
    if not ((g.move.abs()+1e-12 >= np.maximum(.03, 2*g.sigma)) & (g.hedge_move.abs() <= .01)).all():
        raise ValueError("shock")
    long = (g.move > 0) ^ r.phase.endswith("Fade")
    if not (g.leader.eq(g.long.where(long, g.short)) & g.hedge.eq(g.short.where(long, g.long))).all():
        raise ValueError("direction")
    sign = 1 if r.phase.startswith("High") else -1
    if not (((g.cutoff-g.impact)*sign >= 0) & ((g.cutoff-g.hedge_impact)*sign >= 0)).all():
        raise ValueError("liquidity")
    if r.halted and g.iloc[-1].reason != "lock":
        raise ValueError("halt")


def matched(journal):
    j = journal.copy()
    j["band"] = j.phase.str.extract("^(High|Low)", expand=False)
    j["bps"] = 10000*j.net/(j.qty_l*j.long_entry)
    keys = ["period", "band", "bp", "start", "leader", "hedge"]
    keep = keys+["end", "bps", "long_entry", "short_entry", "reason"]
    same = j[j.phase.str.endswith("Trend")][keep].merge(
        j[j.phase.str.endswith("Fade")][keep], on=keys, validate="one_to_one", suffixes=("_trend", "_fade"))
    for a, b in (("long", "short"), ("short", "long")):
        np.testing.assert_allclose(same[a+"_entry_trend"], same[b+"_entry_fade"])
    same["same_exit"] = same.end_trend == same.end_fade
    return same


def run(out):
    audit(out, DEST, MODES, check)
    g = matched(pd.read_csv(out/"journal.csv"))
    g.to_csv(out/"matched.csv", index=False, encoding="utf-8-sig")
    stats = g.groupby(["period", "band", "bp"]).agg(
        common=("start", "size"), same_exit=("same_exit", "sum"),
        trend=("bps_trend", "mean"), fade=("bps_fade", "mean"))
    stats.to_csv(out/"comparison.csv", encoding="utf-8-sig")
    print(stats.round(4).to_string())


if __name__ == "__main__":
    import sys
    run(Path(sys.argv[1]))
