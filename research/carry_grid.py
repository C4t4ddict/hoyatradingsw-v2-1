"""Hourly rolling grid with one resting order per reserved hedge pair."""
from math import floor, sqrt

import numpy as np
import pandas as pd

from research.carry_archive import parts
from research.carry_feed import FUT, STEP
from research.carry_pairs import HOUR, SUNSET, Pairs, save
from research.carry_perp_universe import manifest, market
from research.carry_replay import MONTHS, OUT, epoch
from research.carry_venues import PERIODS
from research.regime_journal import stamp

DEST = OUT/"p48"
MODES = ("Fixed", "Grid", "Outer")
DISCOUNT = .0008


def trades(c, month):
    x = pd.concat([pd.read_csv(FUT/f"{c}-{d}-bars.zip", usecols=[0, 2, 3, 10])
                   for d in parts(month)])
    x.columns = ["t", "top", "bottom", "buy"]
    return x.set_index("t", verify_integrity=True)


def feature(h):
    c = h.close
    vol = np.log(c).diff().rolling(288).std()*sqrt(288)
    center = c.rolling(288).mean()
    valid = ((h.volume.rolling(288).sum() >= 10_000_000)
             & (np.log(c/c.shift(288)).abs() <= vol*.5)
             & h.fresh.rolling(289).min().eq(1))
    return pd.DataFrame(dict(center=center, gap=c/center-1, vol=vol/sqrt(24))).where(
        valid, axis=0).shift().dropna()


def quote(x, mode, bp):
    width = .008 if mode == "Fixed" else max(1.25*x.vol, 2*(2*bp-8)/10000)
    level = floor(abs(x.gap)/width)+1
    side = 1 if x.gap < 0 else -1
    return side, width, level, x.center*(1-side*width*level)


def execution(row, side, price, amount):
    if side*(row.open-price) <= 0:
        return "crossed"
    extreme = row.bottom if side == 1 else row.top
    if not side*(price-extreme) >= .0002*price:
        return "miss"
    aggressive = row.volume-row.buy if side == 1 else row.buy
    return "fill" if aggressive >= 100*amount else "thin"


class Grid(Pairs):
    size = .005
    equal_units = False

    def __init__(self, phase, bp):
        super().__init__(phase, bp, STEP)
        self.meta = {}
        self.orders = []

    def enter(self, rows, signals, t):
        if self.halted or not signals:
            return
        busy = {k for p in self.positions for k in (p.long, p.short)}
        pool = sorted((abs(x.gap), c) for c, x in signals.items()
                      if c not in busy and rows[c].fresh and t >= self.resume.get(c, 0)
                      and t < SUNSET.get(c, float("inf")))
        equity = min(self.cash, self.nav[-1])
        for _ in range(self.limit-len(self.positions)):
            if len(pool) < 2:
                break
            _, c = pool.pop()
            side, width, level, price = quote(signals[c], self.phase, self.bp)
            if price <= 0 or (self.phase == "Outer" and level < 2):
                # Width varies by symbol, so keep searching for outer levels.
                continue
            _, h = pool.pop(0)
            l, s = (c, h) if side == 1 else (h, c)
            n = equity*self.size*(.5 if l in self.probe or s in self.probe else 1)
            status = execution(rows[c], side, price, n)
            self.orders.append(dict(start=stamp(t), maker=c, hedge=h, side=side,
                                    price=price, width=width, level=level, status=status))
            if status != "fill":
                continue
            # The hedge price is observed only after the maker filled. No
            # additional candidate can replace an unfilled reservation.
            filled = dict(rows)
            filled[c] = rows[c]._replace(open=price)
            filled[h] = rows[h]._replace(open=rows[h].close)
            old = len(self.positions)
            super().enter(filled, [(width, l, s)], t)
            if len(self.positions) != old+1:
                raise ValueError("unhedged fill")
            p = self.positions[-1]
            if not np.isclose(p.qty_l*p.price_l, n):
                raise ValueError("reservation size")
            p.entry_saving = n*DISCOUNT
            adverse = (rows[c].low if side == 1 else rows[c].high)
            self.meta[l, s] = dict(maker=c, level=level, side=side,
                                   delay_pnl=n*side*(rows[c].close/price-1),
                                   adverse_pct=100*min(0., side*(adverse/price-1))*n/equity)

    def exit_signal(self, p, rows, t, net):
        gross = rows[p.long].close/p.price_l-rows[p.short].close/p.price_s
        if net > 0 and gross >= p.score:
            return "grid"
        return "timeout" if t+STEP-p.start >= 6*HOUR else ""

    def step(self, rows, offers, t, leaving=()):
        old = len(self.log)
        super().step(rows, offers, t, leaving)
        for r in self.log[old:]:
            r.update(self.meta.pop((r["long"], r["short"])))


def main():
    universe = manifest()
    results = []
    DEST.mkdir(exist_ok=True, parents=True)
    with (DEST/"orders.csv").open("w", encoding="utf-8-sig") as ledger:
        first = True
        for period, start, stop in PERIODS:
            books = [Grid(mode, bp) for mode in MODES for bp in (20, 30)]
            tails = {}
            for i, m in enumerate(MONTHS):
                end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
                begin = max(epoch(m), start)
                if begin >= end:
                    continue
                streams, next_tails, signals = {}, {}, {}
                for c in universe[m]:
                    x = market(c, m, end).join(trades(c, m))
                    h = x[["close", "volume", "fresh"]]
                    if c in tails:
                        h = pd.concat([tails[c], h])
                    next_tails[c] = h.tail(289).copy()
                    f = feature(h).loc[begin:]
                    for r in f[f.index % HOUR == 0].itertuples():
                        signals.setdefault(r.Index, {})[c] = r
                    streams[c] = iter(x.loc[begin:].itertuples(index=False))
                tails = next_tails
                for t in range(begin, end, STEP):
                    rows = {c: next(stream) for c, stream in streams.items()}
                    for b in books:
                        b.step(rows, signals.get(t, ()) if t+STEP < end else (), t,
                               rows if t+STEP == end else ())
                for b in books:
                    if b.orders:
                        pd.DataFrame(b.orders).assign(period=period, phase=b.phase, bp=b.bp).to_csv(
                            ledger, header=first, index=False)
                        first = False
                        b.orders.clear()
                print(m, [len(b.log) for b in books], flush=True)
            results.extend((period, start, b) for b in books)
    save(results, DEST)


if __name__ == "__main__":
    main()
