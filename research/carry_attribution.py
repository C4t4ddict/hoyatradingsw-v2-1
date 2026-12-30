"""Replay signal subsets independently, then attribute account-level changes."""
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd

from research.carry_recurrence import (DAY, KEY, OUT, Recurrence, classify, main, ms,
                                       prepare_for, routes, run, verify)
from research.regime_journal import stamp

DEST = OUT/"p73"
MODES = {k: (k, 4) for k in ("Carry", "Both", "Solo", "Repeat", "Score")}
LABEL = ["period", "phase", "bp"]


def split(plan, scores):
    keys = KEY+["Raw", "anchor", "last_label", "samples"]
    x = plan[KEY+["agreed"]].merge(scores[keys], on=KEY, how="left", validate="one_to_one")
    if x.anchor.isna().any() or (x.anchor > x.start.map(ms)).any():
        raise ValueError("missing or future forecast")
    trained = x.Raw.notna()
    if (trained & (x.last_label.isna() | (x.last_label >= x.anchor-3*DAY)
                   | (x.samples < 100) | ~np.isfinite(x.Raw))).any():
        raise ValueError("training embargo")
    if (x.agreed & ~x.Raw.gt(0)).any():
        raise ValueError("execution without positive forecast")
    x["group"] = np.select([x.agreed, ~trained, x.Raw.gt(0)],
                           ["both", "cold", "positive_unfilled"], default="nonpositive")
    return x


def setup(plan, labels, x):
    base = prepare_for(plan, labels)
    index = {(ms(r.start), r.bp, r.long, r.short): r for r in x.itertuples()}

    def prepare(books, frames, signals, begin, end):
        base(books, frames, signals, begin, end)
        for (t, tag, bp), orders in list(signals.items()):
            if tag != "Repeat" or not begin <= t < end:
                continue
            for score, l, s in orders:
                r = index[t, bp, l, s]
                signals[t, "Both" if r.agreed else "Solo", bp].append((score, l, s))
                if r.Raw > 0:
                    signals[t, "Score", bp].append((score, l, s))
    return prepare


class Account(Recurrence):
    def __init__(self, phase, bp):
        super().__init__(phase, bp)
        self.small = []

    def entry_fraction(self, long, short, t):
        fraction = super().entry_fraction(long, short, t)
        size = min(self.cash, self.nav[-1])*fraction
        probe = long in self.probe or short in self.probe
        if probe and size/2 < 5 <= size:
            self.small.append(dict(start=stamp(t), long=long, short=short, half=size/2))
        return fraction


def attribute(df, value, keys):
    p = df[df.phase.isin(MODES)].pivot(index=keys, columns="phase", values=value)
    if p[list(MODES)].isna().any().any():
        raise ValueError("unmatched accounts")
    p["both_pp"] = ((p.Both-p.Carry)+(p.Repeat-p.Solo))/2
    p["solo_pp"] = ((p.Solo-p.Carry)+(p.Repeat-p.Both))/2
    np.testing.assert_allclose(p.both_pp+p.solo_pp, p.Repeat-p.Carry, atol=1e-10)
    return p.reset_index()


def check(out, x):
    def validate(g, r, discount):
        verify(g, r, discount, modes=MODES)
        a = g[g.kind == "trend"]
        merged = a.merge(x, on=KEY, validate="one_to_one")
        if (len(merged) != len(a) or (r.phase == "Carry" and len(a))
                or (r.phase == "Both" and not merged.agreed.all())
                or (r.phase == "Solo" and merged.agreed.any())
                or (r.phase == "Score" and not merged.Raw.gt(0).all())):
            raise ValueError("invalid signal subset")
        target = merged.before*np.where(merged.agreed, .005, .0025)*np.where(merged.probe, .5, 1.)
        np.testing.assert_allclose(merged.qty_l*merged.long_entry, target)

    run(out, DEST, MODES, validate)
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    s = pd.read_csv(out/"summary.csv")
    old = pd.read_csv(OUT/"p60/summary.csv").query("phase == 'Repeat'").set_index(LABEL)
    metrics = ["ret", "trades", "dd", "stops", "cost", "best72", "net"]
    np.testing.assert_allclose(old[metrics], s.set_index(LABEL).loc[old.index, metrics], atol=1e-9)
    w = pd.read_csv(out/"windows.csv")
    attribute(s, "ret", ["period", "bp"]).to_csv(out/"effect.csv", index=False)
    attribute(w, "net_pct", ["period", "bp", "end"]).to_csv(out/"rolling_effect.csv", index=False)
    j = pd.read_csv(out/"journal.csv")
    j = j.merge(x[KEY+["group"]], on=KEY, how="left", validate="many_to_one")
    j["group"] = j.group.fillna("carry")
    grouped = j.groupby(LABEL+["group"]).agg(trades=("net", "size"), gross=("gross", "sum"),
                                             funding=("funding", "sum"), cost=("cost", "sum"),
                                             net=("net", "sum"), best=("net", "max"))
    grouped["without_best"] = grouped.net-grouped.best
    grouped.to_csv(out/"sources.csv")


def experiment(out):
    out.mkdir(parents=True, exist_ok=True)
    plan = routes()
    labels = classify(plan)
    x = split(plan, pd.read_csv(OUT/"p52/forecasts.csv"))
    x = x[[labels[k] == "Repeat" for k in x[KEY].itertuples(index=False, name=None)]]
    x.to_csv(out/"signals.csv", index=False)
    books = main(DEST, MODES, Account, setup(plan, labels, x))
    pd.DataFrame([dict(period=p, phase=b.phase, bp=b.bp, **r) for p, _, b in books
                  for r in b.small]).to_csv(out/"minimum.csv", index=False)
    check(out, x)


if __name__ == "__main__":
    experiment(Path("../Phase73"))
