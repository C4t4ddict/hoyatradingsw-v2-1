"""Past-only symbol recurrence on Phase 59 trend candidates."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_router import DAY, KEY, OUT, Router, main, ms, routes, run, setup, verify

DEST = OUT/"p60"
MODES = {k: (k, 4) for k in ("Half", "First", "Repeat")}


def classify(plan):
    result = {}
    for (period, bp), group in plan.groupby(["period", "bp"]):
        seen = {}
        for start, batch in group.groupby("start", sort=True):
            t = ms(start)
            for r in batch.itertuples():
                repeated = any(c in seen and seen[c] >= t-7*DAY for c in (r.long, r.short))
                result[period, bp, start, r.long, r.short] = "Repeat" if repeated else "First"
            seen.update(dict.fromkeys(set(batch.long) | set(batch.short), t))
    if len(result) != len(plan):
        raise ValueError("duplicate candidate")
    return result


class Recurrence(Router):
    def __init__(self, phase, bp):
        super().__init__("Half", bp)
        self.phase = self.signal = phase

    def entry_fraction(self, long, short, t):
        return .0025 if self.sources[t, long, short] == "solo" else .005


def prepare_for(plan, labels):
    original = setup(plan, [])
    index = {(ms(s), bp, l, h): mode for (_, bp, s, l, h), mode in labels.items()}

    def prepare(books, frames, signals, begin, end):
        original(books, frames, signals, begin, end)
        for (t, tag, bp), orders in list(signals.items()):
            if tag == "Half" and begin <= t < end:
                for score, l, h in orders:
                    signals[t, index[t, bp, l, h], bp].append((score, l, h))
    return prepare


def audit_results(out, labels):
    def validate(g, r, discount):
        verify(g, r, discount, modes=MODES)
        a = g[g.kind == "trend"]
        for key in a[KEY].itertuples(index=False, name=None):
            if r.phase != "Half" and labels[key] != r.phase:
                raise ValueError("wrong cohort")
        target = a.before*np.where(a.source == "solo", .0025, .005)*np.where(a.probe, .5, 1.)
        np.testing.assert_allclose(a.qty_l*a.long_entry, target)

    run(out, DEST, MODES, validate)
    keys = ["period", "phase", "bp"]
    metrics = ["ret", "dd", "cost", "trades", "stops", "best72", "net"]
    control = pd.read_csv(OUT/"p59/summary.csv").query("phase == 'Half'").set_index(keys)
    actual = pd.read_csv(out/"summary.csv").set_index(keys)
    np.testing.assert_allclose(control[metrics], actual.loc[control.index, metrics], atol=1e-9)
    rows = []
    for key, g in pd.read_csv(out/"journal.csv").groupby(keys):
        for c in sorted(set(g.long.str.removeprefix("spot:")) | set(g.short)):
            mask = (g.long == c) | (g.short == c)
            rows.append((*key, c, mask.sum(), g.net[mask].sum(), g.net[~mask].sum()))
    pd.DataFrame(rows, columns=keys+["coin", "count", "involved", "other"]).to_csv(
        out/"concentration.csv", index=False)


if __name__ == "__main__":
    folder = Path("../Phase60")
    folder.mkdir(exist_ok=True)
    candidates = routes()
    cohorts = classify(candidates)
    candidates["cohort"] = [cohorts[k] for k in candidates[KEY].itertuples(index=False, name=None)]
    candidates.to_csv(folder/"signals.csv", index=False)
    main(DEST, MODES, Recurrence, prepare_for(candidates, cohorts))
    audit_results(folder, cohorts)
