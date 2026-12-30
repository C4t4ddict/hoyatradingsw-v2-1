"""Independently account for spot, perpetual and trend execution in one ledger."""
from datetime import datetime, timedelta
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_divergence_audit import audit
from research.carry_integrated import DEST, MODES


def verify(g, r, _, *, modes=MODES, trend_limit=.005, short_ratio=1., maker_credit=.0008):
    same = np.testing.assert_allclose
    carry = g.kind.eq("carry")
    a, b = g.qty_l*g.long_entry, g.qty_s*g.short_entry
    same(g.gross, g.qty_l*(g.long_exit-g.long_entry)+g.qty_s*(g.short_entry-g.short_exit), atol=1e-8)
    same(g.cost, (a+b+g.qty_l*g.long_exit+g.qty_s*g.short_exit)*r.bp/20000-b*maker_credit*carry)
    same(g.net, g.gross+g.fund_l+g.fund_s-g.cost, atol=1e-8)
    same(g.cash, 3000+g.net.cumsum(), atol=1e-7, rtol=0)
    same([g.cost.sum(), g.net.sum(), len(g), g.reason.eq("stop").sum()],
         [r.cost, r.net, r.trades, r.stops])
    same((a*short_ratio)[~carry], b[~carry])
    same(g.qty_l[carry], g.qty_s[carry])
    if not g.long[carry].eq("spot:"+g.short[carry]).all():
        raise ValueError("spot hedge")
    cap = g.before*np.where(carry, .02, trend_limit)*np.where(g.probe, .5, 1.)
    if (np.maximum(a, b) > cap+1e-8).any():
        raise ValueError("entry size")
    events = [(x.start, 1, x) for x in g.itertuples()]+[(x.end, 0, x) for x in g.itertuples()]
    active, probe, resume = {}, set(), {}
    for t, entering, x in sorted(events, key=lambda k: k[:2]):
        keys = {x.short} if x.kind == "carry" else {x.long, x.short}
        if entering:
            if (any(k in active for k in keys) or bool(probe & keys) != x.probe
                    or any(t < resume.get(k, "") for k in keys)):
                raise ValueError("shared recovery")
            active.update({k: x.Index for k in keys})
            if len(set(active.values())) > 4 or len(set(active.values()) & set(g.index[carry])) > modes[r.phase][1]:
                raise ValueError("slots")
        else:
            for k in keys:
                if active.pop(k) != x.Index:
                    raise ValueError("mismatched exit")
            if x.net < 0 and not x.pause:
                raise ValueError("missing pause")
            if x.pause:
                probe.update(keys)
                later = datetime.fromisoformat(t)+timedelta(hours=72)
                resume.update({k: later.strftime("%Y-%m-%d %H:%M") for k in keys})
            elif x.net > 0:
                probe.difference_update(keys)
    if active or g.buffer_pct.min() <= 0 or not r.safe:
        raise ValueError("risk limits")


def run(out, source=DEST, modes=MODES, verifier=verify):
    audit(out, source, modes, verifier=verifier)
    for name in ("reservations.csv", "decisions.csv"):
        shutil.copyfile(source/name, out/name)
    peaks = pd.read_csv(out/"reservations.csv")
    if peaks.pairs.max() > 4 or peaks.reserve_pct.max() > 20+1e-9:
        raise ValueError("exposure")
    j = pd.read_csv(out/"journal.csv")
    d = pd.read_csv(out/"decisions.csv")
    group = ["period", "phase", "bp", "kind"]
    keys = group+["start", "long", "short"]
    joined = d[d.outcome == "fill"].merge(j, on=keys, how="outer", indicator=True,
                                           validate="one_to_one")
    if not joined._merge.eq("both").all():
        raise ValueError("decision mismatch")
    table = d.groupby(group+["outcome"]).size().unstack(fill_value=0).join(
        j.groupby(group).agg(net=("net", "sum"), best=("net", "max"), cost=("cost", "sum")))
    table.to_csv(out/"contribution.csv", encoding="utf-8-sig")
    print(table.reset_index().query("bp == 20").round(3).to_string(index=False))


if __name__ == "__main__":
    import sys
    run(Path(sys.argv[1]))
