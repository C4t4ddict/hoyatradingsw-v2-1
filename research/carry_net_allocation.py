"""Phase 80. Rank independent shadow entries by already closed net returns."""
from collections import defaultdict
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd

from research.carry_integrated import Combined, DAY, OUT, STEP, is_spot, main, market, ms
from research.carry_integrated_audit import run, verify

DEST = OUT/"p80"
MODES = {m: (m, 4) for m in ("All", "Raw", "Clip", "Buffer")}


def shadow():
    chunks = []
    for p in range(75, 80):
        g = pd.read_csv(OUT/f"p{p}/journal.csv")
        g["size"] = .0035 if p in (76, 79) else .005
        g["ratio"] = 1.
        if p == 75:
            g = g[g.kind == "trend"].copy()
            g.loc[g.source == "solo", "size"] = .0025
        if p == 77:
            g["ratio"] = np.where(g.phase == "Equal", 1.,
                                  np.where(g.long == g["first"], g.beta, 1/g.beta))
        g["strategy"] = str(p)+"-"+g.phase
        g["value"] = 10000*g.net/np.maximum(g.long_entry*g.qty_l, g.short_entry*g.qty_s)
        chunks.append(g[["period", "bp", "strategy", "start", "long", "short", "size",
                         "ratio", "end", "reason", "value"]])
    return pd.concat(chunks, ignore_index=True)


def history(g):
    """Return entry fields and estimates. Keep exit events in a separate stream."""
    entries = g.drop(columns=["end", "reason", "value"]).copy()
    samples, raw, clipped = [], [], []
    times = g.end.map(ms).to_numpy()
    order = times.argsort(kind="stable")
    times = times[order]
    values = g.value.to_numpy()[order]
    for t in g.start.map(ms):
        right = times.searchsorted(t, side="right")
        left = max(right-30, times.searchsorted(t-90*DAY))
        v = values[left:right]
        samples.append(len(v))
        raw.append(v.mean() if len(v) else 0.)
        clipped.append(v.clip(-300, 300).mean() if len(v) else 0.)
    return entries.assign(samples=samples, raw=raw, clipped=clipped)


def select(batch, mode):
    ranked = []
    for r in batch:
        score = 0. if mode == "All" else r.raw if mode == "Raw" else r.clipped
        if mode != "All" and (r.samples < 10 or score <= (20 if mode == "Buffer" else 0)):
            continue
        ranked.append((-score, r.strategy, r.long, r.short, r))
    unique = {}
    for _, _, l, s, r in sorted(ranked, key=lambda x: x[:4]):
        unique.setdefault((l, s), r)
    return list(unique.values())


class Allocation(Combined):
    def __init__(self, phase, bp):
        super().__init__("Trend4", bp)
        self.phase = phase
        self.signal = "P80-"+phase
        self.plan = {}

    def entry_fraction(self, long, short, t):
        r = self.plan[t, long, short]
        cap = r.size*min(self.cash, self.nav[-1])
        if long in self.probe or short in self.probe:
            cap *= .5
        return r.size if cap*min(r.ratio, 1/r.ratio) >= 5 else 0.

    def enter(self, rows, offers, t):
        n = len(self.positions)
        super().enter(rows, offers, t)
        for p in self.positions[n:]:
            if not is_spot(p):
                ratio = self.plan[t, p.long, p.short].ratio
                p.qty_l /= max(1., ratio)
                p.qty_s *= min(1., ratio)

    def exit_signal(self, p, rows, t, net):
        if is_spot(p):
            return super().exit_signal(p, rows, t, net)
        r = self.plan[p.start, p.long, p.short]
        reason = self.exits.get((t+STEP, self.bp, r.strategy, p.start, p.long, p.short))
        if reason:
            return "shadow_"+reason
        if self.boundary:
            raise ValueError("missing shadow close")
        return ""

    def replay(self, *args):
        old = len(self.log)
        super().replay(*args)
        for x in self.log[old:]:
            if x["kind"] == "trend":
                r = self.plan[ms(x["start"]), x["long"], x["short"]]
                x.update(strategy=r.strategy, ratio=r.ratio, size=r.size,
                         samples=r.samples, raw=r.raw, clipped=r.clipped)
            else:
                x.update(strategy="38-Carry", ratio=1.)


def prepare_for(entries, exits):
    def prepare(books, frames, signals, begin, end):
        needed = set()
        for b in books:
            b.exits = exits
            for (t, bp), batch in entries.items():
                if b.bp != bp or not begin <= t < end:
                    continue
                picks = select(batch, b.phase)
                for i, r in enumerate(picks):
                    b.plan[t, r.long, r.short] = r
                    signals[t, b.signal, bp].append((len(picks)-i, r.long, r.short))
                    needed.update((r.long, r.short))
        for c in needed-set(frames):
            frames[c] = market(c, pd.Timestamp(begin, unit="ms").strftime("%Y-%m"), end)
    return prepare


def validate(g, r, discount):
    verify(g, r, discount, modes=MODES, short_ratio=g.ratio)
    a = g[g.kind == "trend"]
    l, s = a.long_entry*a.qty_l, a.short_entry*a.qty_s
    np.testing.assert_allclose(np.maximum(l, s), a.before*a["size"]*np.where(a.probe, .5, 1.))
    if (np.minimum(l, s) < 5-1e-8).any():
        raise ValueError("minimum notional")
    if r.phase != "All":
        score = a.raw if r.phase == "Raw" else a.clipped
        if a.samples.lt(10).any() or score.le(20 if r.phase == "Buffer" else 0).any():
            raise ValueError("score gate")


def audit_entries(out, j, scores):
    """Check score windows, duplicate precedence, shadow exit and concentration."""
    for _, g in j.groupby(["period", "bp", "strategy"]):
        closed = g.sort_values("end", kind="stable")
        times = pd.to_datetime(closed.end).to_numpy()
        values = closed.value.to_numpy()
        expected = []
        for t in pd.to_datetime(g.start).to_numpy():
            past = values[(times <= t) & (times >= t-np.timedelta64(90, "D"))][-30:]
            expected.append((len(past), np.mean(past) if len(past) else 0.,
                             np.mean(past.clip(-300, 300)) if len(past) else 0.))
        np.testing.assert_allclose(scores.loc[g.index, ["samples", "raw", "clipped"]],
                                   expected, atol=1e-9)
    fills = pd.read_csv(out/"journal.csv").query("kind == 'trend'")
    keys = ["period", "bp", "start", "long", "short"]
    for mode in MODES:
        if mode == "All":
            candidates = scores.assign(rank_score=0.)
        else:
            col = "raw" if mode == "Raw" else "clipped"
            ok = scores.samples.ge(10) & scores[col].gt(20 if mode == "Buffer" else 0)
            candidates = scores[ok].assign(rank_score=-scores.loc[ok, col])
        top = candidates.sort_values(["rank_score", "strategy"]).drop_duplicates(keys)
        matched = fills[fills.phase == mode].merge(top, on=keys, how="left",
                                                   validate="one_to_one", suffixes=("", "_top"))
        if not matched.strategy.eq(matched.strategy_top).all():
            raise ValueError("duplicate priority")
    paired = fills.merge(j, on=keys+["strategy"], how="left", validate="many_to_one",
                         suffixes=("", "_original"))
    if not paired.end.le(paired.end_original).all():
        raise ValueError("late or unknown shadow close")
    copied = paired.reason.str.startswith("shadow_")
    if not (paired.end.eq(paired.end_original) & paired.reason.eq(
            "shadow_"+paired.reason_original))[copied].all():
        raise ValueError("premature shadow close")
    fills.groupby(["period", "phase", "bp", "reason"]).net.agg(["size", "sum"]).to_csv(
        out/"exit_reasons.csv")


def experiment(out):
    out.mkdir(exist_ok=True)
    j = shadow()
    scores = pd.concat([history(g) for _, g in j.groupby(["period", "bp", "strategy"])])
    scores.to_csv(out/"scores.csv", index=False)
    entries, exits = defaultdict(list), {}
    for r in scores.itertuples():
        entries[ms(r.start), r.bp].append(r)
    for r in j.itertuples():
        exits[ms(r.end), r.bp, r.strategy, ms(r.start), r.long, r.short] = r.reason
    main(DEST, MODES, Allocation, prepare_for(entries, exits))
    run(out, DEST, MODES, validate)
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    audit_entries(out, j, scores)
    trades = pd.read_csv(out/"journal.csv")
    trades.groupby(["period", "phase", "bp", "strategy"]).agg(
        trades=("net", "size"), net=("net", "sum"), cost=("cost", "sum"),
        best=("net", "max")).to_csv(out/"strategies.csv")


if __name__ == "__main__":
    experiment(Path("../Phase80"))
