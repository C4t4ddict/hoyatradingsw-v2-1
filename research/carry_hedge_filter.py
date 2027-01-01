"""Choose the spot route from five completed minutes, without changing signals."""
from functools import lru_cache
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd

from research.carry_depth import files
from research.carry_integrated import OUT, main
from research.carry_integrated_audit import run, verify
from research.carry_spot_hedge import SpotHedge

DEST = OUT/"p85"
MODES = {k: (k, 4) for k in ("Flow", "FlowFee")}


def measure(frame, t):
    x = frame.set_index(0, verify_integrity=True).reindex(range(t-300000, t, 60000))
    if (not np.isfinite(x.values).all() or (x[[1, 4]] <= 0).any().any()
            or (x[7] < x[10]).any() or (x[10] < 0).any() or x[7].sum() <= 0):
        return np.nan, np.nan, np.nan
    return x[4].iloc[-1]/x[1].iloc[0]-1, 1-x[10].sum()/x[7].sum(), x[7].median()


@lru_cache(None)
def history(coin, t):
    _, _, (spot, _) = files(coin, t)
    frame = pd.read_csv(spot, header=None, usecols=[0, 1, 4, 7, 10])
    if frame[0].min() >= 10**14:
        frame[0] //= 1000
    return measure(frame, t)


class Filter(SpotHedge):
    def route(self, coin, t, amount):
        move, sell, volume = history(coin, t)
        mode = "Now"
        if move <= 0 and sell >= .5 and volume >= 10*amount:
            mode = "Rebate" if self.phase == "FlowFee" else "Limit"
        return mode, dict(route=mode, move=move, sell_share=sell, median_volume=volume)


def validate(g, r, discount):
    passive = g["fill"].eq("passive")
    credit = .0008+(r.bp/20000-.0002)*passive*g.route.eq("Rebate")*g.long_entry/g.short_entry
    verify(g, r, discount, modes=MODES, maker_credit=credit)
    wait = (g.move <= 0) & (g.sell_share >= .5) & (g.median_volume >= 10*g.original)
    hit = wait & (g.low < g.instant*.9998) & (g.sold >= 10*g.original)
    limit = "Rebate" if r.phase == "FlowFee" else "Limit"
    if (not g.route.eq(np.where(wait, limit, "Now")).all()
            or not g["fill"].eq(np.select([hit, wait], ["passive", "fallback"], "instant")).all()
            or (g.worst_pct > g.naked_pct+1e-9).any()):
        raise ValueError("route mismatch")
    np.testing.assert_allclose(g.long_entry, np.select(
        [hit, wait], [g.instant*.9998, g.fallback], g.instant))


def review(out):
    run(out, DEST, MODES, validate)
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    g = pd.read_csv(out/"journal.csv")
    g["possible"] = (g.low < g.instant*.9998) & (g.sold >= 10*g.original)
    g.groupby(["period", "phase", "bp", "fill"]).agg(
        orders=("net", "size"), possible=("possible", "sum"),
        net=("net", "sum"), worst_unhedged=("naked_pct", "min")).to_csv(out/"routes.csv")


if __name__ == "__main__":
    main(DEST, MODES, Filter)
    review(Path("../Phase85"))
