"""Phase 75. Schedule trend exits one full bar after a net signal."""
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd

from research.carry_integrated import STEP, is_spot
from research.carry_recurrence import (
    KEY, OUT, Recurrence, classify, main, ms, prepare_for, routes, run, verify,
)
from research.regime_journal import stamp

DEST = OUT/"p75"
MODES = {k: (k, 4) for k in ("Repeat", "BreakEven", "Trail", "Take")}


class Guard(Recurrence):
    def __init__(self, phase, bp):
        super().__init__(phase, bp)
        self.signal = "Repeat"
        self.marks = {}

    def mark_pair(self, p, a, b, t):
        values = super().mark_pair(p, a, b, t)
        if not is_spot(p):
            p.best = max(getattr(p, "best", -np.inf), values[2])
            self.marks[p.start, p.long, p.short] = p
        return values

    def exit_signal(self, p, rows, t, net):
        reason = super().exit_signal(p, rows, t, net)
        if reason or is_spot(p) or self.phase == "Repeat":
            return reason
        if hasattr(p, "trigger"):
            return "protect" if t >= p.trigger else ""
        unit = p.price_l*p.qty_l
        if p.best >= .02*unit and (
            self.phase == "Take"
            or (self.phase == "BreakEven" and net <= 0)
            or (self.phase == "Trail" and net <= p.best-.01*unit)
        ):
            p.trigger = t+STEP
            p.signal_net = net
        return ""

    def replay(self, *args):
        old = len(self.log)
        super().replay(*args)
        for x in self.log[old:]:
            if x["kind"] == "trend":
                p = self.marks.pop((ms(x["start"]), x["long"], x["short"]))
                x.update(peak_pct=100*p.best/(p.price_l*p.qty_l),
                         trigger=stamp(p.trigger) if hasattr(p, "trigger") else "",
                         signal_net=getattr(p, "signal_net", None))


def audit(out, labels):
    def validate(g, r, discount):
        verify(g, r, discount, modes=MODES)
        a = g[g.kind == "trend"]
        if any(labels[k] != "Repeat" for k in a[KEY].itertuples(index=False, name=None)):
            raise ValueError("unexpected entry")
        target = a.before*np.where(a.source == "solo", .0025, .005)*np.where(a.probe, .5, 1.)
        np.testing.assert_allclose(a.qty_l*a.long_entry, target)
        for x in g[g.reason == "protect"].itertuples():
            if x.kind != "trend" or ms(x.end)-ms(x.trigger) != STEP or x.peak_pct < 2-1e-10:
                raise ValueError("invalid protected exit")

    run(out, DEST, MODES, validate)
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    keys = ["period", "phase", "bp"]
    metrics = ["ret", "dd", "cost", "trades", "stops", "best72", "net"]
    control = pd.read_csv(OUT/"p60/summary.csv").query("phase == 'Repeat'").set_index(keys)
    actual = pd.read_csv(out/"summary.csv").set_index(keys)
    np.testing.assert_allclose(control[metrics], actual.loc[control.index, metrics], atol=1e-9)
    j = pd.read_csv(out/"journal.csv").query("kind == 'trend'")
    base = j[j.phase == "Repeat"][KEY+["end", "net", "qty_l"]]
    pairs = j[j.reason == "protect"].merge(base, on=KEY, how="left", suffixes=("", "_base"),
                                           validate="many_to_one")
    pairs["delta_same_size"] = pairs.net-pairs.net_base*pairs.qty_l/pairs.qty_l_base
    pairs.to_csv(out/"matched.csv", index=False)


def experiment(out):
    out.mkdir(exist_ok=True)
    plan = routes()
    labels = classify(plan)
    main(DEST, MODES, Guard, prepare_for(plan, labels))
    audit(out, labels)


if __name__ == "__main__":
    experiment(Path("../Phase75"))
