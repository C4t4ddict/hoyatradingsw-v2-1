"""Signed taker flow of a completed five-minute candle, not order-book depth."""
import numpy as np
import pandas as pd

from research.carry_archive import parts
from research.carry_feed import FUT, STEP
from research.carry_pairs import HOUR, Pairs, save
from research.carry_perp_universe import manifest, market
from research.carry_replay import MONTHS, OUT, epoch
from research.carry_venues import PERIODS

DEST = OUT/"p45"
MODES = {"Q4": (4, 0), "Q8": (8, 0), "Q12": (12, 0), "C8": (8, 1)}


def quantities(coin, month):
    x = pd.concat([pd.read_csv(FUT/f"{coin}-{d}-bars.zip", usecols=[0, 5, 9])
                   for d in parts(month)])
    x.columns = ["time", "quantity", "buy"]
    if (x.buy < 0).any() or (x.buy > x.quantity).any():
        raise ValueError((coin, month, "taker quantity"))
    return x.set_index("time", verify_integrity=True)


def feature(frame):
    # Compute on the bar just closed. Rolling benchmark ends one bar earlier.
    total = frame.volume.rolling(288).sum().shift()
    score = 2*frame.buy/frame.quantity.where(frame.quantity > 0)-1
    valid = (total >= 10_000_000) & (frame.volume >= total/144) & (score.abs() >= .3)
    return score.where(valid).shift()


def rank(rows):
    longs = [(x.flow, c) for c, x in rows.items() if x.fresh and x.flow > 0]
    shorts = [(x.flow, c) for c, x in rows.items() if x.fresh and x.flow < 0]
    return [(a-b, l, s) for a, l in longs for b, s in shorts]


class Flow(Pairs):
    size = .005
    equal_units = False

    def step(self, rows, offers, t, leaving=()):
        old = len(self.log)
        super().step(rows, offers, t, leaving)
        for r in self.log[old:]:
            r.update(self.entry.pop((r["long"], r["short"])))

    def __init__(self, phase, bp):
        super().__init__(phase, bp, STEP)
        self.entry = {}

    def enter(self, rows, offers, t):
        n = len(self.positions)
        super().enter(rows, offers, t)
        for p in self.positions[n:]:
            self.entry[p.long, p.short] = dict(long_flow=rows[p.long].flow, short_flow=rows[p.short].flow)

    def exit_signal(self, p, rows, t, net):
        return "timeout" if t+STEP-p.start >= MODES[self.phase][0]*HOUR else ""


def main():
    universe = manifest()
    results = []
    for period, start, stop in PERIODS:
        books = [Flow(mode, bp) for mode in MODES for bp in (20, 30)]
        tails = {}
        for i, m in enumerate(MONTHS):
            end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
            begin = max(epoch(m), start)
            if begin >= end:
                continue
            streams, next_tails = {}, {}
            for c in universe[m]:
                x = market(c, m, end).join(quantities(c, m))
                h = x[["quantity", "buy", "volume"]]
                if c in tails:
                    h = pd.concat([tails[c], h])
                next_tails[c] = h.tail(289).copy()
                x["flow"] = feature(h)
                streams[c] = iter(x.loc[begin:].itertuples(index=False))
            tails = next_tails
            for t in range(begin, end, STEP):
                rows = {c: next(stream) for c, stream in streams.items()}
                phase = (t//STEP-1) % 3
                offers = rank(rows) if phase != 2 and t+STEP < end else []
                for b in books:
                    b.step(rows, offers if phase == MODES[b.phase][1] else (), t,
                           rows if t+STEP == end else ())
            print(m, [len(b.log) for b in books], flush=True)
        results.extend((period, start, b) for b in books)
    save(results, DEST)


if __name__ == "__main__":
    main()
