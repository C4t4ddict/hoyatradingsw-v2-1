"""Daily nearest normalized paths, then intraday dislocation or first retrace."""
from collections import defaultdict
from pathlib import Path
from shutil import copyfile

import numpy as np
import pandas as pd

from research.carry_divergence_audit import audit
from research.carry_pairs import DAY, HOUR, Pairs, save
from research.carry_perp_universe import manifest, market
from research.carry_replay import MONTHS, OUT, STEP, epoch
from research.carry_venues import PERIODS
from research.regime_journal import stamp
from research.universe72 import choose, history

DEST = OUT/"p86"
MODES = ("Cross", "Retrace")
N = DAY//STEP


def nearest(x):
    if len(x) != N:
        raise ValueError("incomplete day")
    valid = np.flatnonzero((np.isfinite(x) & (x > 0)).all(axis=0))
    i, j = np.triu_indices(len(valid), 1)
    y = x[:, valid]/x[0, valid]
    distance = np.square(y[:, i]-y[:, j]).sum(axis=0)
    for k in distance.argsort(kind="stable")[:10]:
        a, b = valid[i[k]], valid[j[k]]
        z = np.log(x[:, a]/x[:, b])
        yield a, b, distance[k], z.mean(), max(.01, 2*z.std())


def triggers(z, threshold):
    for k in np.flatnonzero((abs(z[:-1]) < threshold) & (abs(z[1:]) >= threshold))+1:
        yield k, "Cross"
        if k+1 < len(z) and .01 <= np.sign(z[k])*z[k+1] < abs(z[k]):
            yield k+1, "Retrace"


def schedule(prices, begin, end):
    events = defaultdict(list)
    models = []
    for day in range(begin-begin % DAY, end, DAY):
        block = prices.reindex(range(day-DAY, day+DAY, STEP)).to_numpy()
        for i, j, distance, mean, threshold in nearest(block[:N]):
            a, b = prices.columns[[i, j]]
            models.append(dict(day=stamp(day), a=a, b=b, distance=distance,
                               mean=mean, threshold=threshold))
            z = np.log(block[N-1:, i]/block[N-1:, j])-mean
            for k, mode in triggers(z, threshold):
                t = day+k*STEP
                if begin <= t and t+HOUR <= end:
                    l, s = (a, b) if z[k] < 0 else (b, a)
                    events[t, mode].append((abs(z[k]), l, s))
    return events, models


class Distance(Pairs):
    size = .0035
    equal_units = False

    def mark_pair(self, p, a, b, t):
        result = super().mark_pair(p, a, b, t)
        fees = ((p.price_l+a.low)*p.qty_l+(p.price_s+b.high)*p.qty_s)*self.bp/20000
        adverse = ((a.low-p.price_l)*p.qty_l+(p.price_s-b.high)*p.qty_s
                   + p.fund_l+p.fund_s-fees)
        p.worst = min(p.worst, adverse/p.before)
        return result

    def exit_signal(self, p, rows, t, net):
        return "timeout" if t+STEP-p.start >= HOUR else ""


def check(g, r):
    duration = (pd.to_datetime(g.end)-pd.to_datetime(g.start)).dt.total_seconds()
    if (not duration.between(300, 3600).all()
            or (g.qty_l*g.long_entry > g.before*Distance.size*np.where(g.probe, .5, 1.)+1e-8).any()
            or ((g.net < 0) & ~g.pause).any()):
        raise ValueError("duration, size or pause")


def attribution(journal):
    """Break-even cost on fixed fills only. Repricing changes recovery paths."""
    x = journal.copy()
    x["pre_cost"] = x.gross+x.funding
    x["positive"] = x.net > 0
    table = x.groupby(["period", "phase", "bp"]).agg(
        pre_cost=("pre_cost", "sum"), cost=("cost", "sum"), net=("net", "sum"),
        wins=("positive", "sum"), trades=("net", "size"))
    table["break_even_bp"] = table.pre_cost/table.cost*table.index.get_level_values("bp")
    return table


def run(out):
    universe, daily = manifest(), history()
    results, signals, ranks, coverage = [], [], [], []
    for period, start, stop in PERIODS:
        books = [Distance(mode, bp, STEP) for mode in MODES for bp in (20, 30)]
        prior = pd.DataFrame()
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
            prices = pd.DataFrame({c: f.close.where(f.fresh & f.volume.gt(0) & f.close.gt(0))
                                   for c, f in frames.items()})
            joined = pd.concat([prior.reindex(columns=prices.columns), prices])
            events, models = schedule(joined, begin, end)
            prior = prices.tail(N)
            ranks.extend(dict(period=period, **m) for m in models)
            for (t, mode), orders in events.items():
                for score, l, s in orders:
                    signals.append(dict(period=period, phase=mode, start=stamp(t), long=l,
                                        short=s, score=score))
            streams = {c: iter(f.loc[begin:].itertuples(index=False)) for c, f in frames.items()}
            for t in range(begin, end, STEP):
                rows = {c: next(it) for c, it in streams.items()}
                for b in books:
                    b.step(rows, events.get((t, b.phase), ()), t,
                           frames.keys() if t+STEP == end else ())
            print(month, [len(b.log) for b in books])
        results.extend((period, start, b) for b in books)
    save(results, DEST)
    audit(out, DEST, MODES, check=check)
    copyfile(OUT/"p38/journal.csv", out/"phase38_journal.csv")
    for filename, data in (("signals", signals), ("models", ranks), ("coverage", coverage)):
        pd.DataFrame(data).to_csv(out/(filename+".csv"), index=False)
    journal = pd.read_csv(out/"journal.csv")
    attribution(journal).to_csv(out/"attribution.csv")
    linked = journal.merge(pd.DataFrame(signals), on=["period", "phase", "start", "long", "short"],
                           how="left", validate="many_to_one")
    np.testing.assert_allclose(linked.score_x, linked.score_y, equal_nan=False)


if __name__ == "__main__":
    run(Path("../Phase86"))
