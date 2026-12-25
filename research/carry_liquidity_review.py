"""Post-run influence diagnostics only. Never used to generate orders."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_perp_universe import market, manifest
from research.carry_venues import STEP
from research.universe72 import choose, epoch, history, MONTHS


def influence(g):
    profits = g.net.nlargest(3)
    total = g.net.sum()
    return dict(net=total, best=profits.iloc[0], without_one=total-profits.iloc[0],
                without_three=total-profits.sum())


def run(out):
    data = history()
    for m, names in manifest().items():
        if choose(data, epoch(m)) != names:
            raise ValueError(("monthly selection", m))
    j = pd.read_csv(out/"journal.csv")
    stats = []
    for (period, phase, bp), g in j.groupby(["period", "phase", "bp"]):
        stats.append(dict(period=period, phase=phase, bp=bp, **influence(g)))
    pd.DataFrame(stats).to_csv(out/"influence.csv", index=False, encoding="utf-8-sig")
    top = j[(j.period == "3Y") & (j.bp == 20)].nlargest(1, "net").iloc[0]
    start, end = [int(pd.Timestamp(t, tz="Asia/Seoul").timestamp()*1000) for t in (top.start, top.end)]
    m = pd.Timestamp(start, unit="ms").strftime("%Y-%m")
    frames = []
    for side in ("long", "short"):
        c = top[side]
        f = market(c, m, epoch(MONTHS[MONTHS.index(m)+1])).loc[start:end-STEP].copy()
        np.testing.assert_array_equal(f.index, np.arange(start, end, STEP))
        np.testing.assert_allclose([f.open.iloc[0], f.close.iloc[-1]],
                                   [top[side+"_entry"], top[side+"_exit"]])
        f["symbol"] = c
        f["utc"] = pd.to_datetime(f.index, unit="ms", utc=True)
        frames.append(f)
        print(c, f.iloc[[0, -1]].to_string(index=False))
    pd.concat(frames).to_csv(out/"top_path.csv", index=False, encoding="utf-8-sig")


if __name__ == "__main__":
    import sys
    run(Path(sys.argv[1]))
