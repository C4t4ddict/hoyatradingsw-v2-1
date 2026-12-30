"""Ex-post joint inventory certificate. Never imported by order generation."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_broad import candidates, history, load_hours, MONTH, START
from research.carry_capacity import DAY, OUT, PERIODS, STEP, manifest, required_nav, stamp
from research.carry_inventory import LEG_LIMIT, series


def alternatives(x, initial, opening, closing, floor):
    """Per reference: trade gain, initial inventory, final inventory per NAV.

    For nonnegative returns, final equity is at least the starting floor.
    A nonpositive return already satisfies our nonnegative upper bound.
    """
    _, hi, lo, close, volume, payment = x.T
    if (not np.isfinite(x).all() or (volume < 0).any() or (hi < lo).any()
            or (lo < 0).any() or ((lo == 0) & (volume > 0)).any()):
        raise ValueError("invalid bar")
    paid = payment.cumsum()
    qty = volume/np.where(lo > 0, lo, 1.)
    mid = (lo+hi)/2-paid
    order = mid.argsort()
    median = mid[order[np.searchsorted(qty[order].cumsum(), qty.sum()/2)]]
    final = close[-1]
    left = initial if opening else median
    right = final-paid[-1] if closing else median
    refs = np.r_[median, np.linspace(left, right, 9)]
    gain = (np.abs(mid[:, None]-refs)+(hi-lo)[:, None]/2).T@qty/floor
    a = (min(LEG_LIMIT/initial, opening/floor)*(abs(initial-refs)+.0015*initial)
         if opening else np.zeros(len(refs)))
    b = (min(LEG_LIMIT/final, closing/floor)*abs(final-paid[-1]-refs)
         if closing else np.zeros(len(refs)))
    return np.column_stack([gain, a, b])


def upper(terms, slots=8, *, witness=None):
    # At any fixed threshold, the sum of the k largest entries is at most
    # k*threshold plus all positive excesses. Select references separately,
    # then evaluate the exact top-k sum at those references.
    cash, a, b = np.moveaxis(terms, -1, 0)
    if not np.isfinite(terms).all() or (terms < 0).any():
        raise ValueError("invalid bound")
    best = np.inf
    thresholds = np.r_[0., np.geomspace(.00001, .02, 14)]
    for left in thresholds:
        base = cash+np.maximum(a-left, 0)
        for right in thresholds:
            ix = (base+1.05*np.maximum(b-right, 0)).argmin(axis=1)
            c, start, end = terms[np.arange(len(ix)), ix].T
            slope = np.sort(end)[-slots:].sum()
            if slope >= 1:
                continue
            ratio = (1+c.sum()+np.sort(start)[-slots:].sum())/(1-slope)
            if ratio < best:
                best = ratio
                selected = ix.copy()
                record = dict(trade_pct=100*c.sum(), opening_pct=100*np.sort(start)[-slots:].sum(),
                              closing_pct=100*slope)
    if not np.isfinite(best):
        raise ValueError("no finite bound")
    if witness is not None:
        witness.extend(zip(selected, *terms[np.arange(len(selected)), selected].T))
    return dict(**record, target_cap_pct=100*(best-1), excluded=bool(best < 1.05-1e-10))


def terms(*, prior_holdings=False):
    days = [[] for _ in range(29)]
    offset = (START-PERIODS[0][1])//DAY
    coverage = pd.read_csv(OUT/"p38/coverage.csv")
    core = manifest()[MONTH]
    spots = list(coverage[(coverage.month == MONTH) & (coverage.status == "loaded")].coin)
    idx = np.arange(START, START+31*DAY, STEP)
    for spot, names in [(False, core), (True, spots)]:
        for c in names:
            x = series(c, MONTH, idx, spot)
            prev = series(c, "2026-07", np.arange(START-DAY, START, STEP), spot)[-1, 3] if (
                c in (coverage[(coverage.month == "2026-07") & (coverage.status == "loaded")].coin.tolist()
                      if spot else manifest()["2026-07"])) else 0.
            for i, items in enumerate(days):
                a = i*288
                p = x[a-1, 3] if a else prev
                items.append(alternatives(x[a:a+864], p, np.inf if p else 0., np.inf,
                                          required_nav(offset+i)))
    daily = history()
    extra = candidates()
    if len(extra) != 510 or len(core) != 20 or not spots:
        raise ValueError("coverage changed")
    for c in extra:
        f = load_hours(c, daily[c])
        x = f[["open", "high", "low", "close", "quote_volume", "payment"]].to_numpy()
        qty = x[:, 4]/np.where(x[:, 2] > 0, x[:, 2], 1.)
        for i, items in enumerate(days):
            a, b = i*24, i*24+72
            # For starts after Aug 1 allow positions from July. At the end of
            # the three-year test liquidate all extra futures at the latest.
            inherited = prior_holdings and a and x[0, 2] > 0
            opening = qty[a:].sum() if inherited else min(qty[:a].sum(), qty[a:].sum())
            closing = min(qty[:b].sum(), qty[b:].sum())
            if inherited:
                closing = qty[b:].sum()
            items.append(alternatives(x[a:b], x[a-1, 3] if a else 0., opening, closing,
                                      required_nav(offset+i)))
    return days


def controls(out):
    daily, stats, windows = [], [], []
    for mode, folder in [("38", "p38"), ("Repeat", "p60")]:
        for name, group in [("daily", daily), ("summary", stats)]:
            x = pd.read_csv(OUT/folder/(name+".csv"), dtype={"phase": str})
            group.append(x[(x.phase == mode) & (x.bp == 20)])
        for period, start, stop in PERIODS:
            g = daily[-1].query("period == @period")
            if list(g.end) != [stamp(t) for t in range(start+DAY, stop+1, DAY)]:
                raise ValueError("calendar")
            v = np.r_[3000., g.nav]
            w = 100*(v[3:]/v[:-3]-1)
            r, = stats[-1].query("period == @period").itertuples()
            np.testing.assert_allclose([w.max(), (w >= 5).sum(), 100*(v[-1]/3000-1)],
                                       [r.best72, r.hits, r.ret], atol=1e-8)
            windows.append(pd.DataFrame(dict(period=period, phase=mode, start=[stamp(start+i*DAY)
                                        for i in range(len(w))], end=g.end.iloc[2:].values, net_pct=w)))
        j = pd.read_csv(OUT/folder/"journal.csv", dtype={"phase": str})
        j[(j.phase == mode) & (j.bp == 20)].to_csv(out/(folder+"_journal.csv"), index=False)
    for name, group in [("windows", windows), ("summary", stats), ("daily", daily)]:
        pd.concat(group).to_csv(out/(name+".csv"), index=False)


def main(out):
    out.mkdir(exist_ok=True)
    controls(out)
    prior = pd.read_csv("../Phase63/windows.csv")
    result, proof = [], []
    coverage = pd.read_csv(OUT/"p38/coverage.csv")
    spots = coverage[(coverage.month == MONTH) & (coverage.status == "loaded")].coin
    names = manifest()[MONTH]+["spot:"+c for c in spots]+candidates()
    base = terms()
    wider = terms(prior_holdings=True)
    for i, items in enumerate(base):
        r = prior.iloc[i]
        if r.start != stamp(START+i*DAY):
            raise ValueError("alignment")
        np.testing.assert_allclose(r.floor, required_nav((START-PERIODS[0][1])//DAY+i))
        def calculate(data, label):
            witness = []
            bound = upper(np.array(data), witness=witness)
            if bound["excluded"]:
                for c, (ref, gain, a, b) in zip(names, witness, strict=True):
                    proof.append(dict(start=r.start, scenario=label, coin=c, reference_index=ref,
                                      trade=gain, opening=a, closing=b))
            return bound

        expanded = calculate(wider[i], "inherited") if i else {}
        result.append(dict(start=r.start, end=r.end, floor=r.floor, prior_pct=r.upper_100,
                           inherited_pct=expanded.get("target_cap_pct"),
                           instruments=len(items), **calculate(items, "base")))
    pd.DataFrame(proof).to_csv(out/"proof.csv", index=False)
    df = pd.DataFrame(result)
    df.to_csv(out/"joint.csv", index=False)
    print(df.nsmallest(5, "target_cap_pct").to_string(index=False), df.excluded.sum())


if __name__ == "__main__":
    main(Path("../Phase71"))
