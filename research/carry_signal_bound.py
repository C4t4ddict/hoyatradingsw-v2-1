"""Ex-post upper bounds, never imported by the trading engines."""
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_archive import SPOT, parts
from research.carry_feed import STEP, prices
from research.carry_integrated import ms
from research.carry_pairs import DAY, HOUR
from research.carry_perp_universe import market
from research.carry_replay import MONTHS, OUT, epoch
from research.carry_venues import PERIODS
from research.regime_journal import stamp

KEY = ["period", "kind", "start", "long", "short"]


def signals():
    carry = pd.read_csv(OUT/"p38/journal.csv")
    carry["long"], carry["short"], carry["kind"] = "spot:"+carry.coin, carry.coin, "carry"
    trend = pd.read_csv(OUT/"p52/journal.csv")
    trend = trend[trend.phase.isin(["Base", "Raw"])][["period", "start", "long", "short"]].copy()
    trend["kind"] = "trend"
    return pd.concat([carry[KEY+["end", "spot_open", "perp_open"]],
                      trend.drop_duplicates(KEY)], ignore_index=True)


def curves(a, b, carry, pl, ps, bp):
    # Both legs are normalized to the maximum single-leg entry allocation.
    ql, qs = (1/max(pl, ps),)*2 if carry else (1/pl, 1/ps)
    lo, sh = a.close.to_numpy(), b.close.to_numpy()
    flow = b.rate*b.open*qs
    if not carry:
        flow = flow-a.rate*a.open*ql
    flow = flow.to_numpy(copy=True)
    flow[0] = 0.
    gross = (lo-pl)*ql+(ps-sh)*qs+np.cumsum(flow)
    fees = ((lo+pl)*ql+(sh+ps)*qs)*bp/20000
    if carry:
        fees -= .0008*ps*qs
    if not np.isfinite(gross+fees).all():
        raise ValueError("missing price or settlement")
    return np.r_[0., gross-fees], np.r_[0., gross]


def gain(net, free, i, j):
    # The NAV at an inherited start already includes a reserve for exit fees.
    # Dropping that reserve can reduce a positive increment, so take the larger.
    if not 0 <= i < j < len(net):
        raise ValueError("window")
    best = max(0., net[i+1:j+1].max()-net[i])
    generous = max(best, free[i+1:j+1].max()-free[i])
    leverage = 1/.97 if i else 1.
    return best*leverage, generous*leverage


def paths(period, start, stop, jobs):
    pending = defaultdict(list)
    for r in jobs.itertuples():
        t = ms(r.start)
        m = pd.Timestamp(t, unit="ms").strftime("%Y-%m")
        pending[m].append((t, r))
    active = []
    for i, m in enumerate(MONTHS):
        end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
        if max(epoch(m), start) >= end:
            continue
        for t, r in pending[m]:
            expiry = ms(r.end) if r.kind == "carry" else min(t+12*HOUR, end)
            active.append((t, expiry, r, [], []))
        cache = {}
        for t, expiry, r, la, lb in active:
            for c, frames in ((r.long, la), (r.short, lb)):
                if c not in cache:
                    if c.startswith("spot:"):
                        cache[c] = pd.concat([prices(SPOT/f"{c[5:]}USDT-5m-{d}.zip", True)
                                              for d in parts(m)])
                    else:
                        cache[c] = market(c, m, end)
                frames.append(cache[c].loc[max(t, epoch(m)):min(end, expiry)-1].copy())
            if expiry <= end:
                a, b = pd.concat(la), pd.concat(lb)
                for x in (a, b):
                    np.testing.assert_array_equal(x.index, np.arange(t, expiry, STEP))
                yield t, expiry, r, a, b
        active = [x for x in active if x[1] > end]
        print(m, len(cache), flush=True)
    if active:
        raise ValueError("unfinished path")


def run(out):
    out.mkdir(exist_ok=True, parents=True)
    jobs = signals()
    trades = pd.read_csv(OUT/"p53/journal.csv")
    lookup = defaultdict(list)
    for x in trades.itertuples():
        lookup[(x.period, x.kind, x.start, x.long, x.short, x.bp)].append(x)
    results, detail = [], []
    for period, start, stop in PERIODS:
        dates = np.arange(start, stop-3*DAY+1, DAY)
        total = {bp: np.zeros((len(dates), 5)) for bp in (20, 30)}
        for t, expiry, r, a, b in paths(period, start, stop, jobs[jobs.period == period]):
            carry = r.kind == "carry"
            pl, ps = (r.spot_open, r.perp_open) if carry else (a.open.iloc[0], b.open.iloc[0])
            for bp in total:
                net, free = curves(a, b, carry, pl, ps, bp)
                for x in lookup.pop((period, r.kind, r.start, r.long, r.short, bp), []):
                    k = (ms(x.end)-t)//STEP
                    amount = max(x.qty_l*pl, x.qty_s*ps)
                    np.testing.assert_allclose([pl, ps, amount*net[k]], [x.long_entry, x.short_entry, x.net],
                                               rtol=1e-8, atol=1e-8)
                for d in np.flatnonzero((dates < expiry) & (dates+3*DAY > t)):
                    left, right = max(t, dates[d]), min(expiry, dates[d]+3*DAY)
                    best, generous = gain(net, free, (left-t)//STEP, (right-t)//STEP)
                    scale = .02 if carry else .005
                    total[bp][d] += [np.log1p(scale*best), np.log1p(.02*best),
                                     np.log1p(.02*generous), int(carry), int(not carry)]
                    if bp == 20:
                        detail.append(dict(period=period, end=stamp(dates[d]+3*DAY), start=r.start,
                                           long=r.long, short=r.short, kind=r.kind, inherited=t < dates[d],
                                           bound_pct=100*scale*best, full_pct=2*best, free_pct=2*generous))
        for bp, v in total.items():
            for t, row in zip(dates, v):
                original, full, free = 100*np.expm1(row[:3])
                results.append(dict(period=period, bp=bp, start=stamp(t), end=stamp(t+3*DAY),
                                    bound=original, full=full, free=free, carry=int(row[3]), trend=int(row[4])))
    if lookup:
        raise ValueError("unmatched actual trades")
    pd.DataFrame(detail).to_csv(out/"components.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(results).to_csv(out/"bounds.csv", index=False, encoding="utf-8-sig")


if __name__ == "__main__":
    import sys
    run(Path(sys.argv[1]))
