"""Sensitivity to candidate selection. Diagnostics only, not a tradability assertion."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_archive import parts
from research.carry_feed import FUT, STEP, funding, prices
from research.carry_opportunity import slots
from research.carry_pairs import DAY, stamp
from research.carry_pullback import DEST, MONTHS, OUT, epoch
from research.carry_pullback_audit import bounds
from research.carry_venues import PERIODS


def check(dest):
    coverage = pd.read_csv(OUT/"p38/coverage.csv")
    baseline = pd.read_csv(DEST/"slots.csv")
    quality, results = [], []
    for period, start, stop in PERIODS:
        wide = []
        for i, month in enumerate(MONTHS):
            end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
            begin = max(epoch(month), start)
            if begin >= end:
                continue
            frames = {}
            idx = np.arange(begin, end, STEP)
            for row in coverage[coverage.month == month].itertuples():
                c = row.coin
                f = pd.concat([prices(FUT/f"{c}-{p}-bars.zip", False) for p in parts(month)]).reindex(idx)
                f["rate"] = funding(c, month, idx).rate
                valid = np.isfinite(f[["open", "close", "rate"]]).all(axis=1) & (f.open > 0) & (f.close > 0)
                quality.append(dict(month=month, coin=c, original=row.status, bars=len(f),
                                    missing=int((~valid).sum())))
                frames[c] = f
            if len(frames) != 20:
                raise ValueError("universe")
            wide.extend(dict(hours=h, day=(t-start)//DAY, gain=g)
                        for h, t, g in slots(frames, begin, end, start))
        all_slots = pd.DataFrame(wide)
        for h in (1, 4, 12):
            old = baseline[(baseline.period == period) & (baseline.hours == h)]
            new = all_slots[all_slots.hours == h]
            if (old.gain.values > new.gain.values+1e-9).any():
                raise ValueError("expanded coverage reduced opportunity")
            w = bounds(new, h, (stop-start)//DAY, .02)
            print(period, h, int((w < 5).sum()), w.min(), flush=True)
            results.append(pd.DataFrame(dict(period=period, hours=h, end=[stamp(t) for t in range(start+3*DAY, stop+1, DAY)],
                                             upper_pct=w)))
    out = pd.concat(results, ignore_index=True)
    out.to_csv(dest/"expanded.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(quality).to_csv(dest/"quality.csv", index=False, encoding="utf-8-sig")


if __name__ == "__main__":
    import sys
    check(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT/"audit43")
