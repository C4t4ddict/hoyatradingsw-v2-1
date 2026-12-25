"""Compare ex-post envelopes with each observed integrated account window."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_integrated import MODES
from research.carry_replay import OUT


def audit(out):
    b = pd.read_csv(out/"bounds.csv")
    parts = pd.read_csv(out/"components.csv")
    if b.duplicated(["period", "bp", "end"]).any():
        raise ValueError("duplicate window")
    for period, size in (("3Y", 1094), ("91D", 89)):
        for bp in (20, 30):
            g = b[(b.period == period) & (b.bp == bp)]
            t, u = pd.to_datetime(g.start), pd.to_datetime(g.end)
            if (len(g) != size or not t.diff().dropna().dt.total_seconds().eq(86400).all()
                    or not (u-t).dt.total_seconds().eq(259200).all()):
                raise ValueError("window coverage")
    if not ((b.free >= b.full) & (b.full >= b.bound) & (b.bound >= 0)).all():
        raise ValueError("invalid envelope")
    products = (1+parts.set_index(["period", "end"])[["bound_pct", "full_pct", "free_pct"]]/100)
    expected = b[b.bp == 20].set_index(["period", "end"])
    computed = products.groupby(level=[0, 1]).prod().reindex(expected.index, fill_value=1.)
    np.testing.assert_allclose((computed-1)*100, expected[["bound", "full", "free"]], atol=1e-9)
    ref = pd.read_csv(OUT/"p38/daily.csv")
    actual = pd.read_csv(OUT/"p53/daily.csv")
    for phase in ["38", *MODES]:
        for period in ("3Y", "91D"):
            for bp in ((20,) if phase == "38" else (20, 30)):
                nav = ref if phase == "38" else actual[actual.phase == phase]
                nav = nav[(nav.period == period) & (nav.bp == bp)]
                tag = (b.period == period) & (b.bp == bp)
                np.testing.assert_array_equal(b.loc[tag, "end"], nav.end.iloc[2:])
                v = np.r_[3000., nav.nav]
                ret = 100*(v[3:]/v[:-3]-1)
                b.loc[tag, "actual_"+phase] = ret
                if phase != "38" and (ret > b.loc[tag, "bound"].to_numpy()+1e-8).any():
                    raise ValueError("realized above upper bound")
    b.to_csv(out/"comparison.csv", encoding="utf-8-sig", index=False)
    rows = []
    for (period, bp), group in b.groupby(["period", "bp"]):
        for name in ["bound", "full", "free", *[c for c in b if c.startswith("actual_")]]:
            x = group[name].dropna()
            if len(x):
                rows.append(dict(period=period, bp=bp, series=name, windows=len(x), below=(x < 5).sum(),
                                 hits=(x >= 5).sum(), minimum=x.min(), median=x.median(), p95=x.quantile(.95),
                                 maximum=x.max(), peak_end=b.loc[x.idxmax(), "end"]))
    s = pd.DataFrame(rows)
    s.to_csv(out/"summary.csv", encoding="utf-8-sig", index=False)
    print(s[s.bp == 20].round(5).to_string(index=False))


if __name__ == "__main__":
    import sys
    audit(Path(sys.argv[1]))
