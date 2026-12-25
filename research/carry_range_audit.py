"""Independent direct multiplication and comparison to Phase 38 realized NAV."""
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_replay import OUT


def verify(out):
    sessions = pd.read_csv(out/"sessions.csv")
    w = pd.read_csv(out/"windows.csv")
    nav = pd.read_csv(OUT/"p38/daily.csv")
    if sessions.duplicated(["period", "group", "date"]).any():
        raise ValueError("duplicate day")
    for period, size in (("3Y", 1094), ("91D", 89)):
        reference = nav[nav.period == period]
        equity = np.r_[3000., reference.nav]
        target = 100*(equity[3:]/equity[:-3]-1)
        for group in ("Top20", "Liquid", "Archive"):
            g = w[(w.period == period) & (w.group == group)]
            d = sessions[(sessions.period == period) & (sessions.group == group)]
            if len(g) != size or len(d) != size+2 or not d.observed.between(4, d.pool).all():
                raise ValueError("incomplete")
            np.testing.assert_array_equal(g.end, reference.end.iloc[2:])
            ranges = np.array([list(map(float, s.split("|"))) for s in d.ranges])
            if not all(len(set(s.split("|"))) == 8 for s in d.winners):
                raise ValueError("duplicate selection")
            for k, f, q in (("small", .001, .005), ("full", .001, .02), ("free", 0., .02)):
                high = 1+ranges
                long = np.maximum(0., high*(1-f)-(1+f))
                short = np.maximum(0., 1-f-(1+f)/high)
                daily = ((1+q*long[:, :4])*(1+q*short[:, :4])).prod(axis=1)
                # Independent check using the four largest long/short factor ratios.
                ratio = np.sort((1+q*long)/(1+q*short), axis=1)
                unique = (1+q*short).prod(axis=1)*ratio[:, -4:].prod(axis=1)
                np.testing.assert_allclose(100*(unique[:-2]*unique[1:-1]*unique[2:]-1),
                                           g[k+"_unique"], atol=1e-9)
                if (g[k+"_unique"] > g[k]+1e-9).any():
                    raise ValueError("duplicate penalty")
                np.testing.assert_allclose(100*(daily[:-2]*daily[1:-1]*daily[2:]-1), g[k], atol=1e-9)
            w.loc[g.index, "phase38"] = target
    for k in ("small", "full", "free"):
        table = w.pivot(index=["period", "end"], columns="group", values=k)
        if (table.Archive < table[["Top20", "Liquid"]].max(axis=1)-1e-9).any():
            raise ValueError("subset")
    if not ((w.small <= w.full) & (w.full <= w.free)).all():
        raise ValueError("cost/size ordering")
    w.to_csv(out/"comparison.csv", index=False, encoding="utf-8-sig")
    shutil.copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")


if __name__ == "__main__":
    import sys
    verify(Path(sys.argv[1]))
