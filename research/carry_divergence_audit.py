"""Account-level checks for both predeclared directions and both fee scenarios."""
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_ceiling import windows
from research.carry_divergence import DEST, OUT


def verify(g, s, entry_discount=0., *, matched_units=False, short_ratio=1.):
    same = np.testing.assert_allclose
    same(g.gross, g.qty_l*(g.long_exit-g.long_entry)+g.qty_s*(g.short_entry-g.short_exit), atol=1e-8)
    same(g.cost, (g.qty_l*(g.long_entry+g.long_exit)+g.qty_s*(g.short_entry+g.short_exit))*s.bp/20000
         - g.qty_l*g.long_entry*entry_discount)
    same(g.net, g.gross+g.fund_l+g.fund_s-g.cost, atol=1e-8)
    same(g.cash, 3000+g.net.cumsum(), atol=1e-7, rtol=0)
    same([g.cost.sum(), g.net.sum(), len(g), g.reason.eq("stop").sum()],
         [s.cost, s.net, s.trades, s.stops])
    if matched_units:
        same(g.qty_l, g.qty_s)
        limit = .02
    else:
        same(g.qty_l*g.long_entry*short_ratio, g.qty_s*g.short_entry)
        limit = .005
    if (np.maximum(g.qty_l*g.long_entry, g.qty_s*g.short_entry) >
            g.before*np.where(g.probe, limit/2, limit)+1e-8).any():
        raise ValueError("entry limit")
    resume, active, probe = {}, set(), set()
    events = [(r.start, 1, r) for r in g.itertuples()]+[(r.end, 0, r) for r in g.itertuples()]
    for t, opening, r in sorted(events, key=lambda x: x[:2]):
        legs = {r.long, r.short}
        if opening:
            if len(legs) != 2 or legs & active or len(active) >= 8 or bool(legs & probe) != r.probe:
                raise ValueError("overlap or recovery")
            if any(datetime.fromisoformat(t) < resume.get(c, datetime.min) for c in legs):
                raise ValueError("early restart")
            active.update(legs)
        else:
            active.difference_update(legs)
            if r.pause:
                probe.update(legs)
                for c in legs:
                    resume[c] = datetime.fromisoformat(t)+timedelta(hours=72)
            elif r.net > 0:
                probe.difference_update(legs)
    if active or g.buffer_pct.min() <= 0:
        raise ValueError("unclosed or liquidation")


def audit(out, source=DEST, modes=("reverse", "follow"), check=None, entry_discount=0., verifier=verify):
    out.mkdir(exist_ok=True, parents=True)

    def read(name):
        return pd.concat([pd.read_csv(root/(name+".csv"), dtype={"phase": str})
                          for root in (OUT/"p38", source)], ignore_index=True)

    s, d = read("summary"), read("daily")
    j = pd.read_csv(source/"journal.csv")
    results = []
    expected = {(p, m, bp) for p in ("3Y", "91D") for m, bp in (
        ("38", 20), *((mode, cost) for mode in modes for cost in (20, 30)))}
    for i, r in s.iterrows():
        expected.remove((r.period, r.phase, r.bp))

        def select(df):
            return df[(df.period == r.period) & (df.phase == r.phase) & (df.bp == r.bp)]

        if r.phase != "38":
            g = select(j)
            verifier(g, r, entry_discount)
            if check is not None:
                check(g, r)
            s.loc[i, "buffer_min"] = g.buffer_pct.min()
        daily = select(d)
        dates = pd.to_datetime(daily.end)
        if len(daily) != (1096 if r.period == "3Y" else 91) or not dates.diff().dropna().eq(timedelta(days=1)).all():
            raise ValueError("daily coverage")
        w = windows(np.r_[3000., daily.nav])
        np.testing.assert_allclose([w.max(), (w >= 5).sum(), daily.nav.iloc[-1]-3000],
                                   [r.best72, r.hits, r.net], atol=1e-7)
        s.loc[i, "min72"] = w.min()
        s.loc[i, "median72"] = np.median(w)
        s.loc[i, "stop_pct"] = r.stops/r.trades*100 if r.trades else np.nan
        results.append(pd.DataFrame(dict(period=r.period, phase=r.phase, bp=r.bp,
                                         end=daily.end.iloc[2:].values, net_pct=w)))
    if expected:
        raise ValueError("missing scenarios")
    for name, frame in dict(summary=s, windows=pd.concat(results), daily=d, journal=j).items():
        frame.to_csv(out/(name+".csv"), index=False, encoding="utf-8-sig")
    print(s[["period", "phase", "bp", "ret", "cost", "dd", "min72", "best72", "stops",
             "stop_pct", "trades", "safe", "halted"]].round(5).to_string(index=False))


if __name__ == "__main__":
    import sys
    audit(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT/"audit42")
