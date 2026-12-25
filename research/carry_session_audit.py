"""Reconcile trade clocks and net returns with the shared portfolio ledger."""
from pathlib import Path

import pandas as pd

from research.carry_divergence_audit import audit
from research.carry_session import DEST, MODES, NY, SKIP, duration


def check(g, r):
    entry = pd.to_datetime(g.start)
    ny = entry.dt.tz_localize("Asia/Seoul").dt.tz_convert(NY)
    ms = (pd.to_datetime(g.end)-entry).dt.total_seconds()*1000
    if not (ny.dt.hour+ny.dt.minute/60 == MODES[r.phase][0]).all():
        raise ValueError("wrong session")
    if any(d.weekday() >= 5 or d.strftime("%m%d") in SKIP[d.year].split() for d in ny):
        raise ValueError("non-regular session")
    if not (ms.between(300000, duration(r.phase)) & (g.score >= .005-1e-12)).all():
        raise ValueError("duration or spread")
    if not ms[g.reason == "timeout"].eq(duration(r.phase)).all():
        raise ValueError("unexpected time exit")


if __name__ == "__main__":
    import sys
    audit(Path(sys.argv[1]), DEST, MODES, check)
