"""Lagged turnover-normalized price movement and four-hour price shocks."""
from math import sqrt

import numpy as np
import pandas as pd

from research.carry_feed import STEP
from research.carry_pairs import HOUR, Pairs, save
from research.carry_perp_universe import manifest, market
from research.carry_replay import MONTHS, OUT, epoch
from research.carry_venues import PERIODS

DEST = OUT/"p49"
MODES = ("HighTrend", "HighFade", "LowTrend", "LowFade")
WEEK, BLOCK = 7*288, 48
LOOKBACK = WEEK+BLOCK+1


def feature(h):
    # At the open of t, t-48 through t-1 are the completed shock bar.
    returns = np.log(h.close).diff()
    turnover = h.volume.rolling(WEEK).sum().shift(BLOCK+1)
    impact = returns.abs().rolling(WEEK).sum().shift(BLOCK+1)*1e6/turnover
    sigma = returns.rolling(WEEK).std().shift(BLOCK+1)*sqrt(BLOCK)
    change = h.close.shift()/h.open.shift(BLOCK)-1
    valid = ((turnover >= 70_000_000) & sigma.gt(0) & h.volume.rolling(BLOCK).min().shift().gt(0)
             & h.fresh.rolling(LOOKBACK).min().shift().eq(1))
    return pd.DataFrame(dict(impact=impact, sigma=sigma, change=change))[valid].dropna()


def groups(data):
    ordered = sorted(data, key=lambda c: (data[c].impact, c))
    n = len(ordered)//2
    if n < 4:
        return {}
    return {"High": ordered[:n], "Low": ordered[-n:]}


def offers(data, members, fade):
    shocks = sorted((abs(data[c].change)/data[c].sigma, c) for c in members
                    if abs(data[c].change) >= max(.03, 2*data[c].sigma))
    hedges = sorted((abs(data[h].change), h) for h in members if abs(data[h].change) <= .01)
    result = []
    for i, (_, c) in enumerate(shocks):
        for j, (_, h) in enumerate(hedges):
            l, s = (c, h) if (data[c].change > 0) != fade else (h, c)
            result.append(((i+1)*len(hedges)-j, l, s))
    return result


class Liquidity(Pairs):
    size = .005
    equal_units = False

    def __init__(self, phase, bp):
        super().__init__(phase, bp, STEP)
        self.entries = {}

    def enter(self, rows, orders, t):
        n = len(self.positions)
        super().enter(rows, orders, t)
        for p in self.positions[n:]:
            c, h = sorted((p.long, p.short), key=lambda k: abs(self.data[k].change), reverse=True)
            x, y = self.data[c], self.data[h]
            self.entries[p.long, p.short] = dict(leader=c, hedge=h, move=x.change, sigma=x.sigma,
                                                hedge_move=y.change, impact=x.impact, hedge_impact=y.impact,
                                                cutoff=self.cutoff)

    def step(self, rows, orders, t, leaving=()):
        old = len(self.log)
        super().step(rows, orders, t, leaving)
        for r in self.log[old:]:
            r.update(self.entries.pop((r["long"], r["short"])))

    def exit_signal(self, p, rows, t, net):
        return "timeout" if t+STEP-p.start >= 12*HOUR else ""


def main():
    universe = manifest()
    results = []
    for period, start, stop in PERIODS:
        books = [Liquidity(mode, bp) for mode in MODES for bp in (20, 30)]
        tails = {}
        for i, m in enumerate(MONTHS):
            end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
            begin = max(epoch(m), start)
            if begin >= end:
                continue
            streams, next_tails, signals = {}, {}, {}
            for c in universe[m]:
                x = market(c, m, end)
                h = x[["open", "close", "volume", "fresh"]]
                if c in tails:
                    h = pd.concat([tails[c], h])
                next_tails[c] = h.tail(LOOKBACK).copy()
                f = feature(h).loc[begin:]
                for r in f[f.index % (4*HOUR) == 0].itertuples():
                    signals.setdefault(r.Index, {})[c] = r
                streams[c] = iter(x.loc[begin:].itertuples(index=False))
            tails = next_tails
            for t in range(begin, end, STEP):
                rows = {c: next(stream) for c, stream in streams.items()}
                orders = {}
                if t in signals and t+STEP < end:
                    data = {c: r for c, r in signals[t].items() if rows[c].fresh}
                    bands = groups(data)
                    if bands:
                        cutoff = (data[bands["High"][-1]].impact+data[bands["Low"][0]].impact)/2
                        for b in books:
                            b.data, b.cutoff = data, cutoff
                        for group, members in bands.items():
                            for direction in ("Trend", "Fade"):
                                orders[group+direction] = offers(data, members, direction == "Fade")
                for b in books:
                    b.step(rows, orders.get(b.phase, ()), t, rows if t+STEP == end else ())
            print(m, [len(b.log) for b in books], flush=True)
        results.extend((period, start, b) for b in books)
    save(results, DEST)


if __name__ == "__main__":
    main()
