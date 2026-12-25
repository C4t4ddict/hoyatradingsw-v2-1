"""Validate label embargo, forecast coverage, actual fills and reference replay."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_divergence_audit import audit
from research.carry_expected import DAY, DEST, FREEZE, SOURCE, THRESHOLDS, epoch
from research.carry_liquidity_review import influence


def validate_folds(f):
    for (period, bp, month), g in f.groupby(["period", "bp", "month"]):
        anchor = FREEZE if period == "91D" else epoch(month)
        labels = f[(f.period == "3Y") & (f.bp == bp) & (f.end_ms < anchor-3*DAY)]
        if not (g.anchor.eq(anchor) & g.start_ms.ge(anchor) & g.samples.eq(len(labels))).all():
            raise ValueError("training cutoff")
        np.testing.assert_allclose(g.last_label, labels.end_ms.max(), rtol=0)
        ready = g[[*THRESHOLDS, "mean"]]
        if len(labels) >= 100:
            if not np.isfinite(ready).all().all():
                raise ValueError("missing prediction")
            np.testing.assert_allclose(g["mean"], labels.realized.mean())
        elif ready.notna().any().any():
            raise ValueError("premature prediction")


def run(out):
    f = pd.read_csv(DEST/"forecasts.csv")
    validate_folds(f)
    for name in ("journal.csv", "daily.csv", "summary.csv"):
        old, new = [pd.read_csv(path/name) for path in (SOURCE, DEST)]
        old, new = [g[g.phase == "Base"].reset_index(drop=True) for g in (old, new)]
        pd.testing.assert_frame_equal(old[new.columns], new, check_exact=True)
    audit(out, DEST, ("Base", *THRESHOLDS))
    j = pd.read_csv(out/"journal.csv")
    keys = ["period", "bp", "start", "long", "short"]
    cols = keys+["anchor", "last_label", "samples", "realized", "mean", *THRESHOLDS]
    f[cols].to_csv(out/"forecasts.csv", index=False, encoding="utf-8-sig")
    z = j.merge(f[cols], on=keys, how="left", validate="many_to_one")
    if z.samples.isna().any():
        raise ValueError("not a shadow signal")
    stats = []
    for (period, phase, bp), g in z.groupby(["period", "phase", "bp"]):
        if phase == "Base":
            continue
        test = f[(f.period == period) & (f.bp == bp) & f.Raw.notna()]
        accepted = test[phase] > THRESHOLDS[phase]
        if not g[phase].gt(THRESHOLDS[phase]).all():
            raise ValueError("entry threshold")
        stats.append(dict(period=period, phase=phase, bp=bp, tested=len(test), accepted=accepted.sum(),
                          entered=len(g), mae=(test[phase]-test.realized).abs().mean(),
                          naive_mae=(test["mean"]-test.realized).abs().mean(),
                          selected_mean=test.loc[accepted, "realized"].mean(),
                          skipped_mean=test.loc[~accepted, "realized"].mean(), **influence(g)))
    s = pd.DataFrame(stats)
    s.to_csv(out/"validation.csv", index=False, encoding="utf-8-sig")
    print(s[s.bp == 20].round(3).to_string(index=False))


if __name__ == "__main__":
    import sys
    run(Path(sys.argv[1]))
