"""Phase 74. Wait for independent eligible signals after a minimum-size miss."""
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd

from research.carry_attribution import KEY, LABEL, OUT, Recurrence, classify, main, ms
from research.carry_recurrence import prepare_for, routes, run, verify
from research.regime_journal import stamp

DEST = OUT/"p74"
MODES = {k: (k, 4) for k in ("Repeat", "Reentry", "Reduced", "Joint")}


def cap(phase, source):
    if source == "solo":
        return .0025
    return .0035 if phase in ("Reduced", "Joint") else .005


class Recovery(Recurrence):
    def __init__(self, phase, bp):
        super().__init__(phase, bp)
        self.signal = "Repeat"
        self.waiting = {}
        self.alternatives = {}
        self.misses = []
        self.attempts = []

    def entry_fraction(self, long, short, t):
        source = self.sources[t, long, short]
        fraction = cap(self.phase, source)
        half = min(self.cash, self.nav[-1])*fraction/2
        affected = {long, short} & self.probe
        if affected and half < 5:
            self.misses.append(dict(start=stamp(t), long=long, short=short, half=half,
                                    source=source, affected="|".join(sorted(affected))))
            if source == "solo":
                for c in affected:
                    self.waiting[c] = t
        return fraction

    def replay(self, t, rows, trend, tickets, closing, boundary):
        orders = list(trend)
        before = len(self.decisions)
        pending = {}
        for _, l, s in self.alternatives.get(t, ()):
            eligible = [self.waiting[c] for c in (l, s) if c in self.waiting and c in self.probe
                        and self.waiting[c] < t and t >= self.resume.get(c, 0)]
            if eligible and self.phase in ("Reentry", "Joint"):
                orders.append((1e-12, l, s))
                self.sources[t, l, s] = "reentry"
                pending[l, s] = max(eligible)
        super().replay(t, rows, orders, tickets, closing, boundary)
        for _, kind, l, s, status in self.decisions[before:]:
            if kind == "trend" and (l, s) in pending:
                self.attempts.append(dict(start=stamp(t), long=l, short=s, outcome=status,
                                          previous=stamp(pending[l, s])))
        self.waiting = {c: previous for c, previous in self.waiting.items() if c in self.probe}


def setup(plan, labels):
    original = prepare_for(plan, labels)

    def prepare(books, frames, signals, begin, end):
        original(books, frames, signals, begin, end)
        for (t, tag, bp), orders in list(signals.items()):
            if tag == "First" and begin <= t < end:
                for b in books:
                    if b.bp == bp and b.phase in ("Reentry", "Joint"):
                        b.alternatives[t] = [(v, l, s) for v, l, s in orders
                                             if b.sources[t, l, s] == "both"]
    return prepare


def diagnostic(misses, ledger):
    reference = ledger[ledger.phase == "Base"].copy()
    reference["net_rate"] = reference.net/(reference.qty_l*reference.long_entry)
    x = misses.merge(reference[KEY+["net_rate"]], on=KEY, how="left", validate="many_to_one")
    if not np.isfinite(x.net_rate).all():
        raise ValueError("reference missing")
    x["proxy_net"] = x.half*x.net_rate
    return x


def check(out, labels):
    def validate(g, r, discount):
        verify(g, r, discount, modes=MODES)
        a = g[g.kind == "trend"]
        for trade in a.itertuples():
            key = tuple(getattr(trade, k) for k in KEY)
            added = trade.source == "reentry"
            if labels[key] != ("First" if added else "Repeat"):
                raise ValueError("cohort")
            if added and (not trade.probe or r.phase not in ("Reentry", "Joint")):
                raise ValueError("recovery only")
            target = trade.before*cap(r.phase, trade.source)*(.5 if trade.probe else 1.)
            np.testing.assert_allclose(trade.qty_l*trade.long_entry, target)
            if target < 5:
                raise ValueError("minimum")
    run(out, DEST, MODES, validate)
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    s = pd.read_csv(out/"summary.csv").set_index(LABEL)
    old = pd.read_csv(OUT/"p60/summary.csv").query("phase == 'Repeat'").set_index(LABEL)
    fields = ["net", "cost", "dd", "ret", "trades", "best72", "stops"]
    np.testing.assert_allclose(s.loc[old.index, fields], old[fields], atol=1e-9)
    j = pd.read_csv(out/"journal.csv")
    rows = []
    for key, group in j.groupby(LABEL):
        for kind, g in [("account", group), ("trend", group[group.kind == "trend"])]:
            gains = g.net.clip(lower=0).sum()
            rows.append((*key, kind, len(g), g.net.sum(), g.net.max(), g.net.sum()-g.net.max(),
                         100*g.net.max()/gains if gains else np.nan))
    pd.DataFrame(rows, columns=LABEL+["kind", "count", "net", "best", "rest", "share_pct"]).to_csv(
        out/"concentration.csv", index=False)


def experiment(out):
    out.mkdir(exist_ok=True, parents=True)
    plan = routes()
    labels = classify(plan)
    books = main(DEST, MODES, Recovery, setup(plan, labels))
    misses = pd.DataFrame([dict(period=p, phase=b.phase, bp=b.bp, **r)
                           for p, _, b in books for r in b.misses])
    diagnostic(misses, pd.read_csv(OUT/"p52/journal.csv")).to_csv(out/"misses.csv", index=False)
    pd.DataFrame([dict(period=p, phase=b.phase, bp=b.bp, **r) for p, _, b in books
                  for r in b.attempts], columns=LABEL+["start", "long", "short", "outcome",
                                                     "previous"]).to_csv(out/"attempts.csv", index=False)
    check(out, labels)


if __name__ == "__main__":
    experiment(Path("../Phase74"))
