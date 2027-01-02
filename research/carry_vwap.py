"""Fixed six-hour VWAP, two observation frequencies, causal two-leg fee gate."""
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd

from research.carry_archive import parts
from research.carry_distance import Distance, attribution, check
from research.carry_divergence_audit import audit
from research.carry_feed import FUT
from research.carry_pairs import HOUR, save
from research.carry_perp_universe import manifest, market
from research.carry_replay import MONTHS, OUT, STEP, epoch
from research.carry_venues import PERIODS
from research.regime_journal import stamp
from research.universe72 import choose, history

DEST = OUT/"p87"
BASE = {"Five": 1, "Fifteen": 3}
MODES = (*BASE, *(m+"Guard" for m in BASE))
N = 6*HOUR//STEP


def amounts(coin, month, frame):
    x = pd.concat([pd.read_csv(FUT/f"{coin}-{d}-bars.zip", usecols=[0, 5, 7])
                   for d in parts(month)])
    x = x.set_index("open_time", verify_integrity=True).reindex(frame.index)
    np.testing.assert_allclose(x.quote_volume, frame.volume)
    return x.volume


def deviations(x):
    if not np.all(np.diff(x.index) == STEP):
        raise ValueError("non-contiguous clock")
    ok = (x > 0).all(axis=1) & np.isfinite(x).all(axis=1)
    sums = x[["quote", "base"]].where(ok, axis=0).rolling(N).sum()
    return sums.quote/sums.base/x.price-1


def offers(prices, gaps, stride):
    if not prices.index.equals(gaps.index) or not prices.columns.equals(gaps.columns):
        raise ValueError("misaligned signals")
    if list(prices.columns) != sorted(prices.columns):
        raise ValueError("unstable tie order")
    move = prices.diff(stride)
    prev = gaps.shift(stride)
    buy = gaps.where((gaps > 0) & (gaps < prev) & (move > 0), 0.).to_numpy()
    sell = -gaps.where((gaps < 0) & (gaps > prev) & (move < 0), 0.).to_numpy()
    times = prices.index.to_numpy()+STEP
    mask = ((times % (stride*STEP) == 0) & (buy.max(axis=1) > 0)
            & (sell.max(axis=1) > 0))
    for k in np.flatnonzero(mask):
        i, j = buy[k].argmax(), sell[k].argmax()
        yield int(times[k]), prices.columns[i], prices.columns[j], buy[k, i], sell[k, j]


def clears(left, right, bp):
    return min(left, right)*.5 >= 2*bp/10000


def stress_ok(score, bp):
    return Distance.size*(10*score+2*bp/10000) <= .0015


def review(out, signals, coverage):
    audit(out, DEST, MODES, check=check)
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    pd.DataFrame(coverage).to_csv(out/"coverage.csv", index=False)
    signals.to_csv(out/"signals.csv", index=False)
    j = pd.read_csv(out/"journal.csv")
    attribution(j).to_csv(out/"attribution.csv")
    j.loc[j.worst_pct < -.15].to_csv(out/"breaches.csv", index=False)
    guarded = j.phase.str.endswith("Guard")
    if not stress_ok(j.loc[guarded, "score"], j.loc[guarded, "bp"]).all():
        raise ValueError("failed stress gate")
    j["phase"] = j.phase.str.removesuffix("Guard")
    keys = ["period", "phase", "start", "long", "short"]
    z = j.merge(signals, on=keys, how="left", validate="many_to_one")
    np.testing.assert_allclose(z.score, z.left+z.right, equal_nan=False)
    if not (z[["left", "right"]].min(axis=1)*.5 >= 2*z.bp/10000).all():
        raise ValueError("below fee gate")


def run(out):
    universe, daily = manifest(), history()
    results, signals, coverage = [], [], []
    for period, start, stop in PERIODS:
        books = [Distance(mode, bp, STEP) for mode in MODES for bp in (20, 30)]
        prior = {}
        for i, month in enumerate(MONTHS):
            begin = max(start, epoch(month))
            end = min(stop, epoch(MONTHS[i+1])) if i+1 < len(MONTHS) else stop
            if begin >= end:
                continue
            selected = choose(daily, epoch(month), len(daily))
            if selected[:20] != universe[month]:
                raise ValueError("selection mismatch")
            coverage.append(dict(period=period, month=month, archive=len(daily),
                                 eligible=len(selected), selected=" ".join(selected[:20])))
            frames = {c: market(c, month, end) for c in sorted(selected[:20])}
            series = {}
            for c, f in frames.items():
                x = pd.DataFrame(dict(price=f.close.where(f.fresh), quote=f.volume,
                                      base=amounts(c, month, f)))
                series[c] = pd.concat([prior[c], x]) if c in prior else x
            prior = {c: x.tail(N+3) for c, x in series.items()}
            prices = pd.DataFrame({c: x.price for c, x in series.items()}).sort_index()
            gaps = pd.DataFrame({c: deviations(x) for c, x in series.items()}).sort_index()
            events = {}
            for mode, stride in BASE.items():
                for t, l, s, a, b in offers(prices, gaps, stride):
                    if begin <= t and t+HOUR <= end and clears(a, b, 20):
                        signals.append(dict(period=period, phase=mode, start=stamp(t),
                                            long=l, short=s, left=a, right=b))
                        for bp in (20, 30):
                            if clears(a, b, bp):
                                events[t, mode, bp] = [(a+b, l, s)]
                                if stress_ok(a+b, bp):
                                    events[t, mode+"Guard", bp] = [(a+b, l, s)]
            streams = {c: iter(f.loc[begin:].itertuples(index=False)) for c, f in frames.items()}
            for t in range(begin, end, STEP):
                rows = {c: next(it) for c, it in streams.items()}
                for b in books:
                    b.step(rows, events.get((t, b.phase, b.bp), ()), t,
                           frames.keys() if t+STEP == end else ())
            print(month, [len(b.log) for b in books])
        results.extend((period, start, b) for b in books)
    save(results, DEST)
    review(out, pd.DataFrame(signals), coverage)


if __name__ == "__main__":
    run(Path("../Phase87"))
