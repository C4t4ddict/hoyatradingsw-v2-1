"""One shared account for Repeat and either of the Phase 67 gates."""
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd

from research.carry_integrated import HOUR, OUT, STEP, is_spot, main, market, ms
from research.carry_integrated_audit import run, verify
from research.carry_recurrence import Recurrence, classify, prepare_for, routes
from research.carry_regime_switch import audit_edges

DEST = OUT/"p68"
MODES = {m: (m, 4) for m in ("Repeat", "FixedGate", "SwitchGate")}
KEY = ["period", "phase", "bp"]


class Overlay(Recurrence):
    def entry_fraction(self, long, short, t):
        if self.sources[t, long, short] == "gate":
            return .0035
        return super().entry_fraction(long, short, t)

    def exit_signal(self, p, rows, t, net):
        if not is_spot(p) and self.sources[p.start, p.long, p.short] == "gate":
            return "timeout" if t+STEP-p.start >= HOUR else ""
        return super().exit_signal(p, rows, t, net)


def candidates(signals):
    audit_edges(signals)
    result = signals.loc[signals.passed, ["period", "strategy", "bp", "start", "long", "short",
                                         "count", "edge_bp", "state"]].copy()
    result["phase"] = result.strategy+"Gate"
    result["t"] = result.start.map(ms)
    if result.duplicated(["phase", "bp", "t"]).any():
        raise ValueError("duplicate gate")
    return result


def with_gates(original, extra):
    def prepare(books, frames, signals, begin, end):
        original(books, frames, signals, begin, end)
        index = {(b.phase, b.bp): b for b in books}
        for (t, tag, bp), batch in list(signals.items()):
            if tag == "Repeat" and begin <= t < end:
                for phase in ("FixedGate", "SwitchGate"):
                    signals[t, phase, bp].extend(batch)
        for r in extra[(extra.t >= begin) & (extra.t < end)].itertuples():
            orders = signals[r.t, r.phase, r.bp]
            if any((l, s) == (r.long, r.short) for _, l, s in orders):
                continue
            for c in (r.long, r.short):
                if c not in frames:
                    frames[c] = market(c, pd.Timestamp(r.t, unit="ms").strftime("%Y-%m"), end)
            index[r.phase, r.bp].sources[r.t, r.long, r.short] = "gate"
            orders.append((1e-12, r.long, r.short))
    return prepare


def validate(g, r, discount):
    verify(g, r, discount, modes=MODES)
    trend = g[g.kind == "trend"]
    weight = trend.source.map({"both": .005, "solo": .0025, "gate": .0035})
    np.testing.assert_allclose(trend.qty_l*trend.long_entry,
                               trend.before*weight*np.where(trend.probe, .5, 1.))
    gate = trend[trend.source == "gate"]
    if any(ms(x.end)-ms(x.start) > HOUR or r.phase == "Repeat" for x in gate.itertuples()):
        raise ValueError("invalid gate trade")


def contributions(journal):
    rows = []
    for (period, bp), block in journal.groupby(["period", "bp"]):
        baseline = block.loc[block.phase == "Repeat", "net"].sum()
        for phase, g in block.groupby("phase"):
            added = g.source.eq("gate")
            direct = g.net[added].sum()
            change = g.net[~added].sum()-baseline
            np.testing.assert_allclose(direct+change, g.net.sum()-baseline, atol=1e-8)
            rows.append(dict(period=period, phase=phase, bp=bp, added=added.sum(),
                             direct=direct, base_change=change, difference=direct+change))
    return pd.DataFrame(rows)


def experiment(out, signals):
    out.mkdir(parents=True, exist_ok=True)
    plan = routes()
    extra = candidates(signals)
    extra.to_csv(out/"candidates.csv", index=False)
    main(DEST, MODES, Overlay, with_gates(prepare_for(plan, classify(plan)), extra))
    run(out, DEST, MODES, validate)
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    metrics = ["ret", "dd", "cost", "trades", "stops", "best72", "net"]
    control = pd.read_csv(OUT/"p60/summary.csv").query("phase == 'Repeat'").set_index(KEY)
    actual = pd.read_csv(out/"summary.csv").set_index(KEY)
    np.testing.assert_allclose(control[metrics], actual.loc[control.index, metrics], atol=1e-9)
    j = pd.read_csv(out/"journal.csv")
    added = j[j.source == "gate"]
    if len(added.merge(extra, on=KEY+["start", "long", "short"], validate="one_to_one")) != len(added):
        raise ValueError("unapproved order")
    contributions(j).to_csv(out/"impact.csv", index=False)


if __name__ == "__main__":
    experiment(Path("../Phase68"), pd.read_csv("../Phase67/signals.csv"))
