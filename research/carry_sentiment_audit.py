"""Reconcile the unfiltered book with Phase 49 and check every sentiment timestamp."""
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_divergence_audit import audit
from research.carry_liquidity import DEST as BASE
from research.carry_liquidity_audit import check as check_liquidity
from research.carry_liquidity_review import influence
from research.carry_sentiment import DAY, DEST, MODES, snapshot
from research.carry_venues import PERIODS


def check(g, r):
    check_liquidity(g, r)
    date = pd.to_datetime(g.start).dt.tz_localize("Asia/Seoul").dt.tz_convert("UTC").dt.floor("D")
    ms = date.astype("datetime64[ms, UTC]").astype("int64")-(2 if r.phase == "Lag48" else 1)*DAY
    np.testing.assert_array_equal(ms, g.index_ms)
    np.testing.assert_allclose(ms.map(snapshot(DEST/"alternative_me.csv")), g.alternative_me_fng,
                               equal_nan=True)
    if r.phase in ("Joint", "Lag48", "Funding") and not (g.rate_s >= g.rate_l).all():
        raise ValueError("funding differential")
    if r.phase not in ("Base", "Funding"):
        low = (g.move > 0) ^ (r.phase == "WithMood")
        if not np.where(low, g.alternative_me_fng <= 40, g.alternative_me_fng >= 60).all():
            raise ValueError("sentiment direction")


def parity(name):
    old, new = [pd.read_csv(path/name) for path in (BASE, DEST)]
    expected = old[old.phase == "LowTrend"].drop(columns="phase").reset_index(drop=True)
    actual = new[new.phase == "Base"].reset_index(drop=True)
    pd.testing.assert_frame_equal(expected, actual[expected.columns], check_exact=True)


def run(out):
    for name in ("journal.csv", "daily.csv", "summary.csv"):
        parity(name)
    audit(out, DEST, MODES, check)
    shutil.copyfile(DEST/"alternative_me.csv", out/"alternative_me.csv")
    index = snapshot(out/"alternative_me.csv")
    coverage = []
    for period, start, stop in PERIODS:
        for lag in (1, 2):
            step = DAY//6
            for t in range(start+(-start)%step, stop, step):
                key = (t//DAY-lag)*DAY
                coverage.append(dict(period=period, lag=lag, clock_ms=t, index_ms=key, available=key in index))
    clocks = pd.DataFrame(coverage)
    clocks.to_csv(out/"coverage.csv", index=False, encoding="utf-8-sig")
    print(clocks.groupby(["period", "lag"]).available.agg(["size", "sum"]))
    j = pd.read_csv(out/"journal.csv")
    stats = []
    for (period, phase, bp), g in j.groupby(["period", "phase", "bp"]):
        stats.append(dict(period=period, phase=phase, bp=bp, up=(g.move > 0).sum(),
                          down=(g.move < 0).sum(), **influence(g)))
    data = pd.DataFrame(stats)
    data.to_csv(out/"influence.csv", index=False, encoding="utf-8-sig")
    print(data[data.bp == 20].round(4).to_string(index=False))


if __name__ == "__main__":
    import sys
    run(Path(sys.argv[1]))
