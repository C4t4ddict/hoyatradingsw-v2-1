"""One additional minute to hedge an existing short. Public-data simulation only."""
from functools import lru_cache
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd

from research.carry_depth import files
from research.carry_integrated import Combined, OUT, main
from research.carry_integrated_audit import run, verify
from research.carry_pairs import cushion

DEST = OUT/"p84"
MODES = {k: (k, 4) for k in ("Now", "Limit", "Rebate", "Miss")}


@lru_cache(None)
def quotes(coin, t):
    _, (future, _), (spot, _) = files(coin, t)
    f = pd.read_csv(future, usecols=[0, 2]).set_index("open_time", verify_integrity=True)
    s = pd.read_csv(spot, header=None, usecols=[0, 1, 3, 7, 10])
    if s[0].min() >= 10**14:
        s[0] //= 1000
    s = s.set_index(0, verify_integrity=True)
    a = s.loc[t+60000]
    values = (a[1], a[3], a[7]-a[10], s.at[t+120000, 1],
              f.at[t, "high"], f.at[t+60000, "high"])
    if not np.isfinite(values).all() or min(values) < 0 or a[3] <= 0 or a[3] > a[1]:
        raise ValueError((coin, t, "bad quote"))
    return values


def execution(mode, amount, data):
    opening, low, sell, fallback, first, second = data
    limit = opening*(1-.0002)
    if mode == "Now":
        return opening, first, "instant"
    if mode not in MODES:
        raise ValueError(mode)
    filled = mode != "Miss" and low < limit and sell >= 10*amount
    return (limit if filled else fallback, max(first, second),
            "passive" if filled else "fallback")


class SpotHedge(Combined):
    def __init__(self, phase, bp):
        super().__init__("Trend4", bp)
        self.phase = self.signal = phase
        self.meta = {}

    def route(self, coin, t, amount):
        return self.phase, {}

    def enter(self, rows, offers, t):
        n = len(self.positions)
        super().enter(rows, offers, t)
        if len(self.positions) == n:
            return
        original = {r.coin: r for r in offers[1]}
        for p in self.positions[n:]:
            r = original[p.short]
            mode, features = self.route(p.short, t, r.amount)
            data = quotes(p.short, t)
            np.testing.assert_allclose([p.price_l, r.high], [data[0], data[4]], rtol=1e-9)
            price, high, fill = execution(mode, r.amount, data)
            if not 0 < price*p.qty_l <= p.before*(.01 if p.probe else .02)+1e-8:
                raise ValueError("hedge exceeded entry cap")
            p.price_l = price
            if fill == "passive" and mode == "Rebate":
                p.entry_saving += (self.bp/20000-.0002)*price*p.qty_l
            unhedged = (p.price_s-high-p.price_s*(self.bp/20000-.0008))*p.qty_s/p.before
            p.worst = min(p.worst, unhedged)
            p.buffer = min(p.buffer, cushion(high/p.price_s, -1, 0.))
            self.meta[p.short] = dict(fill=fill, original=r.amount, instant=data[0],
                                      low=data[1], sold=data[2], fallback=data[3],
                                      high=high, naked_pct=100*unhedged, **features)

    def replay(self, *args):
        old = len(self.log)
        super().replay(*args)
        for x in self.log[old:]:
            x.update(self.meta.pop(x["short"]))


def validate(g, r, discount):
    passive = g["fill"].eq("passive")
    credit = .0008+(r.bp/20000-.0002)*passive*(r.phase == "Rebate")*g.long_entry/g.short_entry
    verify(g, r, discount, modes=MODES, maker_credit=credit)
    eligible = (g.low < g.instant*.9998) & (g.sold >= 10*g.original)
    expected = eligible & (r.phase in ("Limit", "Rebate"))
    if not passive.eq(expected).all() or (g.worst_pct > g.naked_pct+1e-9).any():
        raise ValueError("hedge execution")
    np.testing.assert_allclose(g.long_entry, g.instant if r.phase == "Now" else
                               np.where(expected, g.instant*.9998, g.fallback))


def execution_impact(g, out):
    """Hold quantities fixed to isolate spot execution from later account changes."""
    x = g[g.phase == "Limit"].copy()
    x["entry_delta"] = (x.instant-x.long_entry)*x.qty_l*(1+x.bp/20000)
    x["maker_volume"] = (x.qty_l*x.long_entry).where(x["fill"] == "passive", 0.)
    x["saved_bp"] = (1-x.long_entry/x.instant)*10000
    x[["period", "bp", "short", "start", "fill", "instant", "long_entry", "qty_l",
       "entry_delta", "saved_bp", "maker_volume", "naked_pct"]].to_csv(
        out/"execution.csv", index=False)
    stats = x.groupby(["period", "bp"]).agg(
        delta=("entry_delta", "sum"), volume=("maker_volume", "sum"),
        orders=("start", "size"), filled=("fill", lambda y: y.eq("passive").sum()))
    stats["discount_needed_bp"] = -10000*stats.delta/stats.volume.replace(0., np.nan)
    stats.to_csv(out/"break_even.csv")


def review(out):
    run(out, DEST, MODES, validate)
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    g = pd.read_csv(out/"journal.csv")
    execution_impact(g, out)
    ref = pd.read_csv(out/"phase38_journal.csv")
    now = g.query("phase == 'Now' and bp == 20")
    keys = ["period", "start", "end", "reason"]
    pd.testing.assert_frame_equal(now[keys].reset_index(drop=True), ref[keys])
    np.testing.assert_allclose(now[["qty_l", "net", "cost", "cash"]],
                               ref[["qty", "net", "cost", "cash"]], atol=1e-8)
    g["price_gain"] = (g.instant-g.long_entry)*g.qty_l
    g["fee_gain"] = (g.bp/20000-.0002)*g.long_entry*g.qty_l*g.phase.eq("Rebate")*g["fill"].eq("passive")
    g.groupby(["period", "phase", "bp", "fill"]).agg(
        orders=("net", "size"), price_gain=("price_gain", "sum"), fee_gain=("fee_gain", "sum"),
        net=("net", "sum"), worst_unhedged=("naked_pct", "min")).to_csv(out/"hedges.csv")


if __name__ == "__main__":
    main(DEST, MODES, SpotHedge)
    review(Path("../Phase84"))
