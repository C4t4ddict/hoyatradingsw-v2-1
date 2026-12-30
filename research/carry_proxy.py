"""Phase 70. Substitute a past-only tracker while the BTC basis pair is open."""
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd

from research.carry_gate_overlay import (KEY, Overlay, candidates, classify, main, prepare_for,
                                         routes, run, with_gates)
from research.carry_integrated import HOUR, OUT, STEP, is_spot, market, ms
from research.carry_integrated_audit import verify
from research.carry_perp_universe import manifest
from research.regime_journal import stamp

DEST = OUT/"p70"
MODES = {name+suffix: (name, 4) for name in ("FixedGate", "SwitchGate") for suffix in ("", "Proxy")}
N = 48*HOUR//STEP


def rankings(frames):
    def series(f):
        if not np.all(np.diff(f.index) == STEP):
            raise ValueError("missing time")
        good = f.fresh & f.open.gt(0) & f.close.gt(0) & f.volume.gt(0)
        return (f.close/f.open-1).where(good)

    btc = series(frames["BTC"])
    metrics = {}
    for c, f in frames.items():
        if c == "BTC":
            continue
        r = series(f)
        corr = r.rolling(N).corr(btc)
        error = ((r-btc).pow(2).rolling(N).mean()*12).pow(.5)*10000
        eligible = corr.ge(.6) & f.volume.rolling(N).sum().ge(2e7)
        metrics[c] = error.where(eligible)
    scores = pd.DataFrame(metrics)
    scores.index = scores.index+STEP
    return scores


def choose(row, other, edge):
    allowed = [(v, c) for c, v in row.items() if c != other and np.isfinite(v)]
    if not allowed:
        return None, None
    error, c = min(allowed)
    return (c if error <= 50 and edge > error else None), error


class Proxy(Overlay):
    def __init__(self, phase, bp):
        super().__init__(phase, bp)
        self.signal = MODES[phase][0]
        self.picks = {}
        self.reviews = []

    def replay(self, t, rows, trend, tickets, closing, boundary):
        review = None
        if trend and self.phase.endswith("Proxy") and any(
                is_spot(p) and p.short == "BTC" for p in self.positions):
            updated = []
            for score, l, s in trend:
                if self.sources[t, l, s] != "gate":
                    updated.append((score, l, s))
                    continue
                c, error, edge = self.picks[t, l, s]
                review = dict(start=stamp(t), original_long=l, original_short=s,
                              edge_bp=edge, error_bp=error, tracker=c, outcome="filtered")
                self.reviews.append(review)
                if c is None:
                    continue
                a, b = (c, s) if l == "BTC" else (l, c)
                if any((x, y) == (a, b) for _, x, y in trend):
                    review["outcome"] = "duplicate"
                    continue
                self.sources[t, a, b] = "gate"
                updated.append((score, a, b))
                review.update(long=a, short=b, outcome="blocked")
            trend = updated
        old = len(self.decisions)
        super().replay(t, rows, trend, tickets, closing, boundary)
        if review and review["outcome"] == "blocked":
            for _, kind, l, s, status in self.decisions[old:]:
                if kind == "trend" and (l, s) == (review["long"], review["short"]):
                    review["outcome"] = status


def prepare(extra):
    plan = routes()
    base = with_gates(prepare_for(plan, classify(plan)), extra)
    universe = manifest()

    def setup(books, frames, signals, begin, end):
        base(books, frames, signals, begin, end)
        month = pd.Timestamp(begin, unit="ms").strftime("%Y-%m")
        for c in universe[month]:
            if c not in frames:
                frames[c] = market(c, month, end)
        errors = rankings({c: frames[c] for c in universe[month]})
        block = extra[(extra.t >= begin) & (extra.t < end)]
        for b in books:
            if not b.phase.endswith("Proxy"):
                continue
            parent = next(x for x in books if x.phase == b.signal and x.bp == b.bp)
            b.sources.update(parent.sources)
            b.picks = {}
            for r in block[(block.phase == b.signal) & (block.bp == b.bp)].itertuples():
                other = r.long if r.short == "BTC" else r.short
                c, err = choose(errors.loc[r.t], other, r.edge_bp)
                b.picks[r.t, r.long, r.short] = (c, err, r.edge_bp)
    return setup


def validate(g, r, discount):
    verify(g, r, discount, modes=MODES)
    a = g[g.kind == "trend"]
    weight = a.source.map({"both": .005, "solo": .0025, "gate": .0035})
    np.testing.assert_allclose(a.qty_l*a.long_entry, a.before*weight*np.where(a.probe, .5, 1.))
    if any(ms(x.end)-ms(x.start) > HOUR for x in a[a.source == "gate"].itertuples()):
        raise ValueError("gate expiry")


def reconcile(out):
    old = pd.read_csv(OUT/"p68/summary.csv").query("phase != 'Repeat'").set_index(KEY)
    actual = pd.read_csv(out/"summary.csv").set_index(KEY)
    metrics = ["ret", "dd", "cost", "trades", "stops", "best72", "net"]
    np.testing.assert_allclose(old[metrics], actual.loc[old.index, metrics], atol=1e-9)
    j = pd.read_csv(out/"journal.csv")
    reviews = pd.read_csv(out/"reviews.csv")
    filled = reviews[reviews.outcome == "fill"]
    keys = KEY+["start", "long", "short"]
    proxy = j[(j.source == "gate") & j.long.ne("BTC") & j.short.ne("BTC")]
    trades = proxy.merge(filled, on=keys, how="outer", indicator=True, validate="one_to_one")
    if not trades._merge.eq("both").all():
        raise ValueError("unmatched substitution")
    for x in trades.itertuples():
        carry = j[(j.period == x.period) & (j.phase == x.phase) & (j.bp == x.bp)
                  & j.long.eq("spot:BTC") & (j.start < x.start) & (j.end > x.start)]
        if len(carry) != 1 or x.error_bp > 50 or not x.edge_bp > x.error_bp:
            raise ValueError("invalid tracker")
    trades.drop(columns="_merge").to_csv(out/"proxy_trades.csv", index=False)
    impacts = []
    for (period, phase, bp), g in j.groupby(KEY):
        if phase.endswith("Proxy"):
            base = actual.loc[(period, phase[:-5], bp), "net"]
            delta = g.net.sum()-base
            p = proxy.loc[proxy.index.intersection(g.index)]
            impacts.append(dict(period=period, phase=phase, bp=bp, count=len(p), direct=p.net.sum(),
                                other=delta-p.net.sum(), delta=delta))
    pd.DataFrame(impacts).to_csv(out/"impact.csv", index=False)


def experiment(out):
    out.mkdir(parents=True, exist_ok=True)
    extra = candidates(pd.read_csv("../Phase67/signals.csv"))
    results = main(DEST, MODES, Proxy, prepare(extra))
    pd.DataFrame([dict(period=period, phase=b.phase, bp=b.bp, **row)
                  for period, _, b in results for row in b.reviews]).to_csv(out/"reviews.csv", index=False)
    run(out, DEST, MODES, validate)
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    reconcile(out)


if __name__ == "__main__":
    experiment(Path("../Phase70"))
