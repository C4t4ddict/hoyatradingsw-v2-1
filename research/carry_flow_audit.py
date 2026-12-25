"""Audit entry clocks, paired legs, signed flow and 10s/5m proxy differences."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_divergence_audit import audit
from research.carry_flow import DEST, MODES, quantities, OUT
from research.carry_flow_sample import DATE, COINS, START, QUARTER


def check(g, r):
    hours, shift = MODES[r.phase]
    entry = pd.to_datetime(g.start)
    minutes = (pd.to_datetime(g.end)-entry).dt.total_seconds()/60
    if not (entry.dt.minute % 15 == 5*(shift+1)).all() or not minutes.between(5, hours*60).all():
        raise ValueError("unexpected timing")
    if not (g.long_flow.between(.3, 1) & g.short_flow.between(-1, -.3)).all():
        raise ValueError("wrong side")
    np.testing.assert_allclose(g.long_flow-g.short_flow, g.score)
    if r.halted and g.iloc[-1].reason != "lock":
        raise ValueError("missing lock")


def sample():
    rows = []
    for c in COINS:
        df = pd.read_csv(DEST/f"{c}-sample.csv")
        if not np.array_equal(df.time_ms, START+np.arange(96)*QUARTER) or not (df.coin == c).all():
            raise ValueError("sample timing")
        bars = quantities(c, DATE[:7]).loc[df.time_ms]
        df["bar"] = (2*bars.buy/bars.quantity-1).values
        df["same_sign"] = np.sign(df.oi10) == np.sign(df.oi300)
        df["gap"] = (df.oi300-df.bar).abs()
        df["utc"] = pd.to_datetime(df.time_ms, unit="ms")
        rows.append(df)
    return pd.concat(rows, ignore_index=True)


def run(out):
    audit(out, DEST, MODES, check)
    q = sample()
    q.to_csv(out/"sample.csv", index=False, encoding="utf-8-sig")
    print(q.same_sign.sum(), len(q), q.oi10.corr(q.oi300), q.gap.max(), q.gap.median())


if __name__ == "__main__":
    import sys
    run(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT/"audit45")
