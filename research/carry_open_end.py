"""Ex-post compound targets with no forced liquidation at the sample end."""
from pathlib import Path

import numpy as np
import pandas as pd

from research.carry_joint_bound import (DAY, MONTH, OUT, PERIODS, START, STEP, alternatives,
                                        candidates, controls, history, load_hours, manifest,
                                        required_nav, series, stamp, upper)

RATES = (1., .1, .01, .001)


def spans():
    for n in range(1, 11):
        for i in range(32-3*n):
            yield i, i+3*n


def limits(x, a, b, inherited):
    # No post-window trading data are used in either quantity bound.
    if inherited:
        return np.inf, np.inf
    low, volume = x[:b, 2], x[:b, 4]
    if ((low <= 0) & (volume > 0)).any():
        raise ValueError("invalid low")
    q = volume/np.where(low > 0, low, 1.)
    return q[:a].sum(), q.sum()


def inputs():
    coverage = pd.read_csv(OUT/"p38/coverage.csv")
    spots = coverage[coverage.status == "loaded"].groupby("month").coin.apply(list).to_dict()
    idx = np.arange(START, START+31*DAY, STEP)
    for spot, names in [(False, manifest()), (True, spots)]:
        for c in names[MONTH]:
            x = series(c, MONTH, idx, spot)
            prev = (series(c, "2026-07", np.arange(START-DAY, START, STEP), spot)[-1, 3]
                    if c in names["2026-07"] else 0.)
            yield ("spot:" if spot else "")+c, x, 288, prev
    daily = history()
    for c in candidates():
        f = load_hours(c, daily[c])
        x = f[["open", "high", "low", "close", "quote_volume", "payment"]].to_numpy()
        yield c, x, 24, 0.


def scaled(x, a, b, previous, floor):
    initial = x[a-1, 3] if a else previous
    inherited = bool(x[0, 2] > 0 and initial > 0)
    q0, q1 = limits(x, a, b, inherited)
    full = alternatives(x[a:b], initial, q0, q1, floor)
    for rate in RATES:
        if rate == 1:
            yield full
        elif inherited:
            yield full*np.array([rate, 1., 1.])
        else:
            reduced = x[a:b].copy()
            reduced[:, 4] *= rate
            yield alternatives(reduced, initial, q0*rate, q1*rate, floor)


def required_rate(terms, target, proof):
    """Keep full inventory even at lower participation; only scale turnover."""
    strongest = 0.
    for fraction in (.05, .1, .15, .2, .25, .3):
        w = []
        r = upper(terms*np.array([fraction, 1., 1.]), witness=w)
        room = (1+target/100)*(1-r["closing_pct"]/100)-1-r["opening_pct"]/100
        if room <= 0:
            continue
        if r["trade_pct"] <= 0:
            raise ValueError("no trading capacity")
        rate = 100*room*fraction/(r["trade_pct"]/100)
        if rate > strongest:
            strongest = rate
            proof[:] = [(ref, g/fraction, a, b) for ref, g, a, b in w]
    return strongest


def main(out):
    out.mkdir(exist_ok=True, parents=True)
    controls(out)
    offset = (START-PERIODS[0][1])//DAY
    data = list(inputs())
    names = [c for c, *_ in data]
    if len(set(names)) != 544 or len(data) != 544:
        raise ValueError("universe")
    rows, evidence, floors, strongest = [], [], [], 0.
    for i, j in spans():
        floor = required_nav(offset+i)
        target = 100*(1.05**((j-i)//3)-1)
        values = np.array([list(scaled(x, i*n, j*n, prev, floor)) for _, x, n, prev in data])
        if i:
            witness = []
            need = required_rate(values[:, 0], target, witness)
            floors.append(dict(start=stamp(START+i*DAY), end=stamp(START+j*DAY), days=j-i,
                               target_pct=target, required_pct=need))
            if need > strongest:
                strongest = need
                pd.DataFrame(witness, index=names, columns=["ref", "turnover", "opening", "closing"]
                             ).to_csv(out/"minimum_proof.csv", index_label="coin")
        for k, rate in enumerate(RATES):
            proof = []
            result = upper(values[:, k], witness=proof)
            result.pop("excluded")
            cap = result.pop("target_cap_pct")
            label = dict(start=stamp(START+i*DAY), end=stamp(START+j*DAY),
                         days=j-i, participation=rate*100)
            rows.append(dict(**label, floor=floor, july_allowed=i > 0, target_pct=target,
                             upper_pct=cap, excluded=cap < target-1e-9, **result))
            if rate >= .1:
                evidence.extend(dict(**label, coin=c, reference=int(ref), trade=g, opening=a, closing=b)
                                for c, (ref, g, a, b) in zip(names, proof, strict=True))
        if not i:
            print("days", j, flush=True)
    pd.DataFrame(floors).to_csv(out/"participation.csv", index=False)
    df = pd.DataFrame(rows)
    df.to_csv(out/"bounds.csv", index=False)
    pd.DataFrame(evidence).to_csv(out/"proof.csv", index=False)
    print(df[df.july_allowed].groupby(["days", "participation"]).excluded.sum().unstack())


if __name__ == "__main__":
    main(Path("../Phase72"))
