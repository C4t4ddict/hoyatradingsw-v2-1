"""Execution sensitivity of Phase 80 Buffer under shared recovery and capacity."""
from collections import defaultdict
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd

from research.carry_integrated import OUT, STEP, main, market, ms
from research.carry_integrated_audit import run, verify
from research.carry_net_allocation import Allocation, history, select, shadow
from research.regime_journal import stamp

DEST = OUT/"p81"
MODES = {"Base4": (0, 4), "Base3": (0, 3), "Late4": (STEP, 4),
         "Late3": (STEP, 3), "Stress": (STEP, 3)}


class Execution(Allocation):
    def __init__(self, phase, bp):
        super().__init__(phase, bp)
        self.signal = "P81-"+phase
        self.delay, self.slots = MODES[phase]
        self.ordinal = 0

    def degrade(self, tickets):
        for order in tickets:
            self.ordinal += 1
            if self.ordinal % 5 == 0 and order.outcome == "filled":
                order = order._replace(outcome="stress_miss")
            yield order

    def replay(self, t, rows, trend, tickets, closing, boundary):
        if self.phase == "Stress" and tickets:
            tickets = list(self.degrade(tickets))
        if self.delay and trend:
            pending = []
            for item in trend:
                _, l, s = item
                strategy = self.plan[t, l, s].strategy
                if (t, self.bp, strategy, t, l, s) in self.exits:
                    self.decisions.append((t, "trend", l, s, "expired"))
                else:
                    pending.append(item)
            trend = pending
        old = len(self.log)
        super().replay(t, rows, trend, tickets, closing, boundary)
        for x in self.log[old:]:
            x["signal_time"] = (stamp(ms(x["start"])-self.delay)
                                if x["kind"] == "trend" else x["start"])


def prepare_for(entries, exits):
    shifted = {delay: {(end, bp, tag, start+delay, l, s): reason
                       for (end, bp, tag, start, l, s), reason in exits.items()}
               for delay in (0, STEP)}

    def prepare(books, frames, signals, begin, end):
        needed = set()
        for b in books:
            b.exits = shifted[b.delay]
            for (original, bp), picks in entries.items():
                t = original+b.delay
                if bp != b.bp or not begin <= original < end:
                    continue
                for i, r in enumerate(picks):
                    if t >= end:
                        b.decisions.append((original, "trend", r.long, r.short, "boundary_cancel"))
                        continue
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
    if ((np.minimum(l, s) < 5-1e-8).any() or a.samples.lt(10).any() or a.clipped.le(20).any()
            or not (a.start.map(ms)-a.signal_time.map(ms)).eq(MODES[r.phase][0]).all()):
        raise ValueError("size, gate or timing")
    if r.halted != g.reason.eq("lock").any():
        raise ValueError("account stop")


def reconcile_orders(out, decisions):
    tickets = pd.read_csv(OUT/"p38/orders.csv").rename(columns={"coin": "short"})
    tickets["ordinal"] = tickets.groupby("period").cumcount()+1
    expected = tickets.outcome.replace({"filled": "fill"})
    tickets["expected"] = expected.mask(expected.eq("fill") & tickets.ordinal.mod(5).eq(0),
                                        "stress_miss")
    actual = decisions.query("phase == 'Stress' and kind == 'carry'")
    keys = ["period", "start", "short"]
    for bp in (20, 30):
        merged = tickets.merge(actual[actual.bp == bp], on=keys, how="outer",
                               validate="one_to_one", suffixes=("_original", ""))
        if not (merged.outcome.eq("blocked") | merged.outcome.eq(merged.expected)).all():
            raise ValueError("unexpected stress outcome")
    rows = []
    for (period, bp), g in decisions[decisions.kind == "trend"].groupby(["period", "bp"]):
        for slots in (3, 4):
            baseline = g[g.phase == f"Base{slots}"].copy()
            delayed = g[g.phase == f"Late{slots}"].copy()
            delayed.loc[delayed.outcome != "boundary_cancel", "start"] = delayed.loc[
                delayed.outcome != "boundary_cancel", "start"].map(lambda x: stamp(ms(x)-STEP))
            paired = baseline.merge(delayed, on=keys+["long"], how="outer",
                                    validate="one_to_one", suffixes=("_base", "_late"))
            if paired[["outcome_base", "outcome_late"]].isna().any().any():
                raise ValueError("delay changed proposal set")
            rows.append(paired)
    pd.concat(rows).to_csv(out/"paired_orders.csv", index=False)


def review(out, j):
    run(out, DEST, MODES, validate)
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    trades = pd.read_csv(out/"journal.csv")
    baseline = pd.read_csv(OUT/"p80/journal.csv").query("phase == 'Buffer'")
    cols = ["period", "bp", "strategy", "start", "end", "long", "short", "reason",
            "qty_l", "qty_s", "net", "cash", "cost"]
    actual = trades[trades.phase == "Base4"]
    pd.testing.assert_frame_equal(actual[cols].reset_index(drop=True),
                                  baseline[cols].reset_index(drop=True), atol=1e-9)
    keys = ["period", "bp", "strategy", "signal_time", "long", "short"]
    trend = trades[trades.kind == "trend"]
    check = trend.merge(j.rename(columns={"start": "signal_time"}), on=keys, how="left",
                        suffixes=("", "_model"), validate="many_to_one")
    if not check.end.le(check.end_model).all():
        raise ValueError("expired position")
    copied = check.reason.str.startswith("shadow_")
    if not (check.end.eq(check.end_model) & check.reason.eq(
            "shadow_"+check.reason_model))[copied].all():
        raise ValueError("early shadow close")
    group = ["period", "phase", "bp"]
    trades.assign(stop=trades.reason.isin(["stop", "shadow_stop"])).groupby(group).agg(
        stops=("stop", "sum"), trades=("net", "size"), net=("net", "sum"),
        best=("net", "max")).to_csv(out/"risk.csv")
    decisions = pd.read_csv(out/"decisions.csv")
    reconcile_orders(out, decisions)
    decisions.groupby(group+["kind", "outcome"]).size().rename("n").to_csv(out/"outcomes.csv")


def experiment(out):
    out.mkdir(exist_ok=True)
    j = shadow()
    scores = pd.concat([history(g) for _, g in j.groupby(["period", "bp", "strategy"])])
    entries, exits = defaultdict(list), {}
    for r in scores.itertuples():
        entries[ms(r.start), r.bp].append(r)
    for r in j.itertuples():
        exits[ms(r.end), r.bp, r.strategy, ms(r.start), r.long, r.short] = r.reason
    selected = {k: select(batch, "Buffer") for k, batch in entries.items()}
    main(DEST, MODES, Execution, prepare_for({k: v for k, v in selected.items() if v}, exits))
    review(out, j)


if __name__ == "__main__":
    experiment(Path("../Phase81"))
