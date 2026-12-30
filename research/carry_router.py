"""A causal shared book for overlapping momentum filters and independent early signals."""
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_early_feed import BARS
from research.carry_integrated import Combined, DAY, HOUR, OUT, STEP, is_spot, main, market, ms
from research.carry_integrated_audit import run, verify
from research.regime_journal import stamp

DEST = OUT/"p59"
MODES = {m: (m, 4) for m in ("Trend4", "ML4", "Half", "Gate", "Plus")}
KEY = ["period", "bp", "start", "long", "short"]


def eligible(history, t):
    closed = [net for end, net in history if t-93*DAY < end <= t-3*DAY]
    return len(closed), sum(closed)-max(closed, default=0.)


def routes(source=OUT):
    df = pd.read_csv(source/"p52/journal.csv")
    agreed = set(map(tuple, df.loc[df.phase == "Raw", KEY].values))
    history, plan = defaultdict(list), []
    for r in df[df.phase == "Base"].sort_values("start").itertuples():
        t = ms(r.start)
        hit = (r.period, r.bp, r.start, r.long, r.short) in agreed
        if hit:
            agreed.remove((r.period, r.bp, r.start, r.long, r.short))
        past = history[r.period, r.bp]
        n, edge = eligible(past, t)
        plan.append(dict(period=r.period, bp=r.bp, start=r.start, long=r.long, short=r.short,
                         agreed=hit, samples=n, trimmed_net=edge, allowed=hit or (n >= 20 and edge > 0)))
        if not hit:
            past.append((ms(r.end), r.net))
    if agreed:
        raise ValueError("ML outside trend universe")
    return pd.DataFrame(plan)


class Router(Combined):
    def __init__(self, phase, bp):
        super().__init__("ML4" if phase == "ML4" else "Trend4", bp)
        self.phase = phase
        if phase in ("Half", "Gate", "Plus"):
            self.signal = phase
        self.sources = {}

    def entry_fraction(self, long, short, t):
        return .0025 if self.phase == "Half" and self.sources[t, long, short] == "solo" else .005

    def exit_signal(self, p, rows, t, net):
        if not is_spot(p) and self.sources[p.start, p.long, p.short] == "early" and t+STEP-p.start >= 6*HOUR:
            return "timeout"
        return super().exit_signal(p, rows, t, net)

    def replay(self, *args):
        before = len(self.log)
        super().replay(*args)
        for x in self.log[before:]:
            x["source"] = "carry" if x["kind"] == "carry" else self.sources[ms(x["start"]), x["long"], x["short"]]


def extra_frame(c, t):
    start = t-HOUR
    with np.load(BARS/f"{c}-{start}.npz") as z:
        x = z["data"]
    if x.shape != (84, 6) or not np.isfinite(x).all():
        raise ValueError("early bars")
    f = pd.DataFrame(x, columns=["open", "close", "volume", "high", "low", "rate"],
                     index=start+np.arange(84)*STEP)
    f["fresh"] = True
    return f


def setup(plan, extra):
    lookup = {(ms(r.start), r.bp, r.long, r.short): r for r in plan.itertuples()}

    def prepare(books, frames, signals, begin, end):
        for (t, tag, bp), orders in list(signals.items()):
            if tag != "Base" or not begin <= t < end:
                continue
            for score, l, s in orders:
                r = lookup[t, bp, l, s]
                for b in books:
                    if b.bp == bp:
                        b.sources[t, l, s] = "both" if r.agreed else "solo"
                signals[t, "Half", bp].append((score, l, s))
                if r.allowed:
                    for mode in ("Gate", "Plus"):
                        signals[t, mode, bp].append((score, l, s))
        sparse = defaultdict(dict)
        for r in extra:
            t = ms(r.start)
            if not begin <= t < end:
                continue
            b = next(b for b in books if b.bp == r.bp and b.phase == "Plus")
            key = t, r.long, r.short
            if key in b.sources:
                continue
            b.sources[key] = "early"
            signals[t, "Plus", b.bp].append((1e-9, r.long, r.short))
            if "BTC" not in frames:
                frames["BTC"] = market("BTC", pd.Timestamp(t, unit="ms").strftime("%Y-%m"), end)
            c = r.short if r.long == "BTC" else r.long
            if c not in frames and t not in sparse[c]:
                sparse[c][t] = extra_frame(c, t)
        for c, pieces in sparse.items():
            frames[c] = pd.concat(pieces.values()).reindex(range(begin, end, STEP))
    return prepare


def validate(g, r, discount):
    verify(g, r, discount, modes=MODES)
    a = g[g.kind == "trend"]
    limit = np.where((r.phase == "Half") & a.source.eq("solo"), .0025, .005)
    np.testing.assert_allclose(a.qty_l*a.long_entry, a.before*limit*np.where(a.probe, .5, 1.))
    early = a[a.source == "early"]
    if len(early) and (r.phase != "Plus" or
                       (pd.to_datetime(early.end)-pd.to_datetime(early.start) > pd.Timedelta(hours=6)).any()):
        raise ValueError("external signal expiry")


def check(out):
    run(out, DEST, MODES, validate)
    keys = ["period", "phase", "bp"]
    metrics = ["ret", "cost", "dd", "trades", "stops", "best72"]
    controls = pd.read_csv(OUT/"p53/summary.csv")
    controls = controls[controls.phase.isin(["Trend4", "ML4"])].set_index(keys)
    actual = pd.read_csv(DEST/"summary.csv").set_index(keys)
    np.testing.assert_allclose(controls[metrics], actual.loc[controls.index, metrics], atol=1e-10)
    j = pd.read_csv(out/"journal.csv")
    j.groupby(keys+["source"]).agg(trades=("net", "size"), net=("net", "sum"),
                                    cost=("cost", "sum")).to_csv(out/"sources.csv")


if __name__ == "__main__":
    out = Path("../Phase59")
    out.mkdir(exist_ok=True)
    plan = routes()
    plan.to_csv(out/"routes.csv", index=False)
    x = pd.read_csv(OUT/"p56/journal.csv", usecols=KEY+["phase"])
    main(DEST, MODES, Router, setup(plan, list(x[x.phase == "Follow6"].itertuples())))
    check(out)
