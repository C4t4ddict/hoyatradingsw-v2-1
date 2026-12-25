"""Hourly range breaks with a matched entry clock for all five experiments."""
import numpy as np
import pandas as pd

from research.carry_feed import STEP
from research.carry_pairs import HOUR, Pairs, save
from research.carry_perp_universe import manifest, market
from research.carry_replay import MONTHS, OUT, epoch
from research.carry_venues import PERIODS

DEST = OUT/"p47"
MODES = ("Base", "Volume", "Hold", "Both", "Fade")
LOOKBACK = 288+12+3


def feature(x):
    prior = x.volume.rolling(288).sum().shift(16)
    turn = 24*x.volume.rolling(12).sum().shift(4)/prior
    hi = x.close.rolling(144).max().shift(16)
    lo = x.close.rolling(144).min().shift(16)
    signal = x.close.shift(4)
    up, down = signal/hi-1, signal/lo-1
    delta = np.select([up >= .001, down <= -.001], [up, down], default=0.)
    valid = ((prior >= 10_000_000) & x.fresh.rolling(LOOKBACK).min().shift().eq(1)
             & x.close.rolling(LOOKBACK).min().shift().gt(0) & turn.gt(0))
    hold = np.where(delta > 0, x.close.rolling(3).min().shift() > hi,
                    x.close.rolling(3).max().shift() < lo)
    back = x.close.shift().between(lo, hi)
    return pd.DataFrame(dict(delta=delta, multiple=turn, hold=hold, back=back,
                             move=(signal/x.open.shift(15)-1).abs()))[valid]


def accepts(mode, x):
    return {"Base": True, "Volume": x.multiple >= 2, "Hold": x.hold,
            "Both": x.hold and x.multiple >= 2, "Fade": x.back}[mode]


def orders(data, mode):
    hedges = sorted((x.move, c) for c, x in data.items() if x.delta == 0)
    leaders = sorted((abs(x.delta), c) for c, x in data.items() if x.delta and accepts(mode, x))
    result = []
    for i, (_, c) in enumerate(leaders):
        for j, (_, h) in enumerate(hedges):
            l, s = (c, h) if (data[c].delta > 0) != (mode == "Fade") else (h, c)
            result.append((i*len(hedges)+len(hedges)-j, l, s))
    return result


class Breakout(Pairs):
    size = .005
    equal_units = False

    def __init__(self, phase, bp):
        super().__init__(phase, bp, STEP)
        self.entries = {}

    def enter(self, rows, offers, t):
        n = len(self.positions)
        super().enter(rows, offers, t)
        for p in self.positions[n:]:
            c = p.long if self.data[p.long].delta else p.short
            x = self.data[c]
            self.entries[p.long, p.short] = dict(leader=c, delta=x.delta, multiple=x.multiple,
                                                hold=x.hold, back=x.back)

    def step(self, rows, offers, t, leaving=()):
        old = len(self.log)
        super().step(rows, offers, t, leaving)
        for r in self.log[old:]:
            r.update(self.entries.pop((r["long"], r["short"])))

    def exit_signal(self, p, rows, t, net):
        return "timeout" if t+STEP-p.start >= 8*HOUR else ""


def main():
    universe = manifest()
    results = []
    for period, start, stop in PERIODS:
        books = [Breakout(mode, bp) for mode in MODES for bp in (20, 30)]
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
                for r in f[f.index % HOUR == 3*STEP].itertuples():
                    signals.setdefault(r.Index, {})[c] = r
                streams[c] = iter(x.loc[begin:].itertuples(index=False))
            tails = next_tails
            for t in range(begin, end, STEP):
                rows = {c: next(stream) for c, stream in streams.items()}
                offers = {}
                if t in signals and t+STEP < end:
                    data = {c: r for c, r in signals[t].items() if rows[c].fresh}
                    offers = {mode: orders(data, mode) for mode in MODES}
                    for b in books:
                        b.data = data
                for b in books:
                    b.step(rows, offers.get(b.phase, ()), t, rows if t+STEP == end else ())
            print(m, [len(b.log) for b in books], flush=True)
        results.extend((period, start, b) for b in books)
    save(results, DEST)


if __name__ == "__main__":
    main()
