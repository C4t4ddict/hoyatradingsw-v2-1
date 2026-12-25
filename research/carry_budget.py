"""Sizing from past adverse moves in a shared funding and momentum account."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_integrated import Combined, DEST as BASE, OUT, STEP, is_spot, main, ms
from research.carry_integrated_audit import run, verify

DEST = OUT/"p58"
MODES = {"Trend4": ("Base", 4), "TrendRisk": ("Base", 4), "ML4": ("Raw", 4), "MLRisk": ("Raw", 4)}


def shock(a, b, t):
    idx = np.arange(t-289*STEP, t, STEP)
    if idx[0] < max(a.index[0], b.index[0]):
        return np.nan
    x, y = a.reindex(idx), b.reindex(idx)
    prev = x.close.to_numpy()[:-1]
    ref = y.close.to_numpy()[:-1]
    lo, hi = x.low.to_numpy()[1:], y.high.to_numpy()[1:]
    if not all(np.isfinite(v).all() and v.min() > 0 for v in (prev, ref, lo, hi)):
        return np.nan
    return (np.maximum(0, 1-lo/prev)+np.maximum(0, hi/ref-1)).max()


def fraction(move, bp):
    return min(.02, .00075/(max(.05, 2*move)+bp/5000)) if np.isfinite(move) else .005


def prepare(books, frames, signals, begin, end):
    moves = {}
    for (t, _, _), batch in signals.items():
        if begin <= t < end:
            for _, l, s in batch:
                if (t, l, s) not in moves:
                    moves[t, l, s] = shock(frames[l], frames[s], t)
    for b in books:
        b.moves = moves


class Budget(Combined):
    def __init__(self, phase, bp):
        super().__init__(phase.replace("Risk", "4"), bp)
        self.phase = phase
        self.total = self.peak_used = self.total_trend = 0.
        self.movement = {}

    def entry_fraction(self, long, short, t):
        key = t, long, short
        move = self.moves[key]
        self.movement[key] = move
        return fraction(move, self.bp) if self.phase.endswith("Risk") else .005

    def enter(self, rows, offers, t):
        super().enter(rows, offers, t)
        used = trend = 0.
        for p in self.positions:
            value = (p.qty_l*rows[p.long].open+p.qty_s*rows[p.short].open)/self.nav[-1]
            used += value
            if not is_spot(p):
                trend += value
        self.total += used
        self.total_trend += trend
        self.peak_used = max(self.peak_used, used)

    def replay(self, *args):
        old = len(self.log)
        super().replay(*args)
        for r in self.log[old:]:
            if r["kind"] == "trend":
                r["shock"] = self.movement[ms(r["start"]), r["long"], r["short"]]


def validate(g, r, discount):
    a = g[g.kind == "trend"]
    limits = np.array([fraction(x, r.bp) for x in a.shock]) if r.phase.endswith("Risk") else .005
    verify(g, r, discount, modes=MODES, trend_limit=.02)
    np.testing.assert_allclose(a.qty_l*a.long_entry, a.before*limits*np.where(a.probe, .5, 1.))


def check(out):
    run(out, DEST, MODES, validate)
    control = pd.read_csv(BASE/"summary.csv")
    current = pd.read_csv(DEST/"summary.csv")
    keys = ["period", "phase", "bp"]
    fields = ["ret", "dd", "trades", "stops", "cost", "best72"]
    c = control[control.phase.isin(["Trend4", "ML4"])].set_index(keys)
    np.testing.assert_allclose(c[fields], current.set_index(keys).loc[c.index, fields], atol=1e-10)


if __name__ == "__main__":
    out = Path("../Phase58")
    out.mkdir(exist_ok=True)
    stats = []
    for period, _, b in main(DEST, MODES, Budget, prepare):
        stats.append(dict(period=period, phase=b.phase, bp=b.bp, mean_pct=b.total*100/(len(b.nav)-1),
                          trend_pct=b.total_trend*100/(len(b.nav)-1), peak_pct=b.peak_used*100,
                          best_net=max(x["net"] for x in b.log), net=sum(x["net"] for x in b.log)))
    pd.DataFrame(stats).to_csv(out/"usage.csv", index=False)
    check(out)
