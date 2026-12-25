"""Disjoint reservation, fee and fill reconciliation for the range grid."""
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_divergence_audit import audit
from research.carry_grid import DEST, MODES


def check(g, r):
    entry = pd.to_datetime(g.start)
    age = (pd.to_datetime(g.end)-entry).dt.total_seconds()/60
    if not (entry.dt.minute.eq(0) & age.between(5, 360)).all():
        raise ValueError("grid clock")
    if r.phase == "Outer" and g.level.min() < 2:
        raise ValueError("inner level")
    if r.phase == "Fixed":
        np.testing.assert_allclose(g.score, .008)
    elif g.score.min() < (4*r.bp-16)/10000-1e-12:
        raise ValueError("cost floor")
    wins = g[g.reason == "grid"]
    if not ((wins.net > 0) & (wins.gross >= wins.score*wins.qty_l*wins.long_entry-1e-9)).all():
        raise ValueError("premature exit")
    if r.halted and g.iloc[-1].reason != "lock":
        raise ValueError("no lock")


def reconcile(orders, j):
    keys = ["period", "phase", "bp"]
    clock = keys+["start"]
    reserved = pd.concat([orders[clock+[k]].rename(columns={k: "symbol"}) for k in ("maker", "hedge")])
    if reserved.duplicated().any() or orders.groupby(clock).size().max() > 4:
        raise ValueError("reservation")
    fills = orders[orders.status == "fill"]
    joined = fills.merge(j, how="outer", on=clock+["maker", "side", "level"],
                         validate="one_to_one", indicator=True)
    if not joined._merge.eq("both").all():
        raise ValueError("fill mismatch")
    buy = joined.side == 1
    np.testing.assert_allclose(joined.price, joined.long_entry.where(buy, joined.short_entry))
    np.testing.assert_allclose(joined.width, joined.score)
    if not (joined.hedge.eq(joined.short.where(buy, joined.long)) &
            joined.maker.eq(joined.long.where(buy, joined.short))).all():
        raise ValueError("pair mismatch")
    counts = orders.groupby(keys+["status"]).size().unstack(fill_value=0)
    counts["placed"] = counts.drop(columns=["crossed"], errors="ignore").sum(axis=1)
    counts["fill_pct"] = 100*counts["fill"]/counts.placed
    joined["saving"] = joined.qty_l*joined.long_entry*.0008
    return counts.join(joined.groupby(keys).agg(delay=("delay_pnl", "sum"), saving=("saving", "sum"),
                       adverse=("adverse_pct", "min"), grid=("reason", lambda r: (r == "grid").sum())))


def run(out):
    audit(out, DEST, MODES, check, entry_discount=.0008)
    result = reconcile(pd.read_csv(DEST/"orders.csv"), pd.read_csv(out/"journal.csv"))
    result.to_csv(out/"fills.csv", encoding="utf-8-sig")
    with (DEST/"orders.csv").open("rb") as src:
        import gzip
        with gzip.open(out/"orders.csv.gz", "wb") as dst:
            shutil.copyfileobj(src, dst)
    print(result.round(5).to_string())


if __name__ == "__main__":
    import sys
    run(Path(sys.argv[1]))
