"""Compare keeping the BTC basis position with a delayed, costed handoff."""
from collections import deque
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd

from research.carry_gate_overlay import (KEY, Overlay, candidates, classify, main, prepare_for,
                                         routes, run, with_gates)
from research.carry_integrated import HOUR, OUT, STEP, is_spot, ms
from research.carry_integrated_audit import verify
from research.carry_rank import SUNSET
from research.regime_journal import stamp

DEST = OUT/"p69"
MODES = {name+suffix: (name, 4) for name in ("FixedGate", "SwitchGate") for suffix in ("", "Swap")}
WINDOW = 72*HOUR


def compare(age, net, expected, keep, fee):
    if age < WINDOW:
        return "short_history"
    if net <= 0:
        return "nonpositive"
    return "request" if expected > max(0., keep)+fee else "retain"


class Replacement(Overlay):
    def __init__(self, phase, bp):
        super().__init__(phase, bp)
        self.signal = MODES[phase][0]
        self.paid = deque()
        self.last_net = 0.
        self.pending = None
        self.reviews = []
        self.edges = {}

    def mark_pair(self, p, a, b, t):
        previous = p.fund_s
        result = super().mark_pair(p, a, b, t)
        if is_spot(p) and p.short == "BTC":
            if p.start == t:
                self.paid.clear()
            self.last_net = result[2]
            if p.fund_s != previous:
                self.paid.append((t, p.fund_s-previous))
        return result

    def review(self, p, t, offer):
        _, l, s = offer
        other = s if l == "BTC" else l
        while self.paid and self.paid[0][0] < t-WINDOW:
            self.paid.popleft()
        paid = sum(v for _, v in self.paid)
        edge = self.edges[t, l, s]
        size = min(self.cash, self.nav[-1])*.0035*(.5 if other in self.probe else 1)
        expected = size*(edge-10)/10000
        fee = (p.qty_l*p.price_l+p.qty_s*p.price_s)*self.bp/20000
        choice = compare(t-p.start, self.last_net, expected, paid, fee)
        if t+STEP+HOUR > self.end:
            choice = "boundary"
        elif (any(other in (q.long, q.short) for q in self.positions)
              or t < self.resume.get(other, 0) or t+STEP >= SUNSET.get(other, float("inf"))
              or size < 5):
            choice = "unavailable"
        row = dict(start=stamp(t), long=l, short=s, held=stamp(p.start), prior_net=self.last_net,
                   paid=paid, edge_bp=edge, expected=expected, fee=fee, choice=choice, outcome="")
        self.reviews.append(row)
        return row

    def replay(self, t, rows, trend, tickets, closing, boundary):
        pending, self.pending = self.pending, None
        request = None
        if pending:
            when, offer, record = pending
            if t != when:
                raise ValueError("late handoff")
            _, l, s = offer
            self.sources[t, l, s] = "gate"
            trend = [*trend, offer]
        if self.phase.endswith("Swap") and trend and not pending and not self.halted:
            btc = next((p for p in self.positions if is_spot(p) and p.short == "BTC"), None)
            if btc:
                for offer in trend:
                    if self.sources[t, offer[1], offer[2]] != "gate":
                        continue
                    review = self.review(btc, t, offer)
                    if review["choice"] == "request":
                        request = (t+STEP, offer, review)
                        break
        old = len(self.log)
        # Closing instructions for this bar are not consulted by review().
        if request:
            closing = {"BTC": "replace", **closing}
        super().replay(t, rows, trend, tickets, closing, boundary)
        if pending:
            record["outcome"] = "filled" if any(
                p.start == t and (p.long, p.short) == (l, s) for p in self.positions
            ) or any(r["start"] == stamp(t) and (r["long"], r["short"]) == (l, s)
                     for r in self.log[old:]) else "blocked"
        if request:
            closed, = [x for x in self.log[old:] if x["long"] == "spot:BTC"]
            review.update(exit_net=closed["net"], exit_reason=closed["reason"])
            if closed["reason"] == "replace" and not closed["pause"]:
                self.pending = request
            else:
                review["outcome"] = "pause" if closed["pause"] else "other_exit"


def prepare(extra):
    plan = routes()
    base = with_gates(prepare_for(plan, classify(plan)), extra)

    def setup(books, frames, signals, begin, end):
        base(books, frames, signals, begin, end)
        for b in books:
            b.end = end
            if b.phase.endswith("Swap"):
                parent = next(x for x in books if x.phase == b.signal and x.bp == b.bp)
                b.sources.update(parent.sources)
                b.edges = {(r.t, r.long, r.short): r.edge_bp for r in extra.itertuples()
                           if r.phase == b.signal and r.bp == b.bp and begin <= r.t < end}
    return setup


def validate(g, r, discount):
    verify(g, r, discount, modes=MODES)
    a = g[g.kind == "trend"]
    weights = a.source.map({"gate": .0035, "both": .005, "solo": .0025})
    np.testing.assert_allclose(a.qty_l*a.long_entry, a.before*weights*np.where(a.probe, .5, 1.))
    if any(ms(x.end)-ms(x.start) > HOUR for x in a[a.source == "gate"].itertuples()):
        raise ValueError("expiry")


def reconcile(out):
    from research.regime_journal import stamp

    j = pd.read_csv(out/"journal.csv")
    reviews = pd.read_csv(out/"reviews.csv")
    rows = []
    for r in reviews[reviews.choice == "request"].itertuples():
        t = ms(r.start)
        if (t-ms(r.held) < WINDOW or r.prior_net <= 0
                or r.expected <= max(r.paid, 0)+r.fee):
            raise ValueError("unexpected request")
        book = j[(j.phase == r.phase) & (j.period == r.period) & (j.bp == r.bp)]
        end = stamp(t+STEP)
        closed, = book[(book.long == "spot:BTC") & (book.start == r.held)].itertuples()
        if closed.end != end or closed.reason != r.exit_reason:
            raise ValueError("missing close")
        filled = book[(book.start == end) & (book.long == r.long) & (book.short == r.short)]
        if len(filled) != int(r.outcome == "filled") or (closed.pause and len(filled)):
            raise ValueError("invalid handoff")
        rows.append(dict(period=r.period, phase=r.phase, bp=r.bp, decision=r.start, exit=end,
                         long=r.long, short=r.short, expected=r.expected, keep=max(0., r.paid),
                         reserve=r.fee, closed_net=closed.net, outcome=r.outcome,
                         new_net=filled.net.sum(), new_cost=filled.cost.sum()))
    swaps = pd.DataFrame(rows)
    swaps.to_csv(out/"handoffs.csv", index=False)
    totals = []
    for (period, phase, bp), g in j.groupby(KEY):
        if not phase.endswith("Swap"):
            continue
        base = j[(j.period == period) & (j.phase == phase[:-4]) & (j.bp == bp)]
        change = g.groupby("source").net.sum().subtract(base.groupby("source").net.sum(), fill_value=0)
        delta = g.net.sum()-base.net.sum()
        np.testing.assert_allclose(change.sum(), delta, atol=1e-8)
        totals.append(dict(period=period, phase=phase, bp=bp, delta=delta, **change.to_dict()))
    pd.DataFrame(totals).to_csv(out/"impact.csv", index=False)


def experiment(out):
    out.mkdir(exist_ok=True, parents=True)
    extra = candidates(pd.read_csv("../Phase67/signals.csv"))
    results = main(DEST, MODES, Replacement, prepare(extra))
    reviews = pd.DataFrame([dict(period=period, phase=b.phase, bp=b.bp, **r)
                            for period, _, b in results for r in b.reviews])
    reviews.to_csv(out/"reviews.csv", index=False)
    run(out, DEST, MODES, validate)
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    old = pd.read_csv(OUT/"p68/summary.csv").query("phase != 'Repeat'").set_index(KEY)
    new = pd.read_csv(out/"summary.csv").set_index(KEY)
    metrics = ["ret", "dd", "cost", "trades", "stops", "best72", "net"]
    np.testing.assert_allclose(old[metrics], new.loc[old.index, metrics], atol=1e-9)
    reconcile(out)
    return reviews


if __name__ == "__main__":
    experiment(Path("../Phase69"))
