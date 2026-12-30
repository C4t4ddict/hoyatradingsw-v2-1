"""Lagged Alternative.me Fear & Greed Index and settled funding filters."""
import json
from pathlib import Path

import pandas as pd

from research.carry_feed import STEP
from research.carry_liquidity import LOOKBACK, Liquidity, feature, groups, offers
from research.carry_pairs import DAY, HOUR, save
from research.carry_perp_universe import manifest, market
from research.carry_replay import MONTHS, OUT, epoch
from research.carry_venues import PERIODS

DEST = OUT/"p51"
MODES = ("Base", "Against", "WithMood", "Funding", "Joint", "Lag48")


def snapshot(path):
    values = {}
    for x in Path(path).read_text(encoding="utf-8-sig").splitlines():
        if not x.strip():
            continue
        t, v = map(int, x.split(","))
        if t % DAY or t in values or not 0 <= v <= 100:
            raise ValueError("invalid Alternative.me index")
        values[t] = v
    return values


def extract(source, dest):
    raw = json.loads(Path(source).read_text())
    rows = sorted((int(x["timestamp"])*1000, int(x["value"])) for x in raw["data"])
    text = "".join(f"{t},{v}\n" for t, v in rows if PERIODS[0][1]-2*DAY <= t < PERIODS[-1][2]-DAY)
    Path(dest).write_text(text)
    return snapshot(dest)


def lagged(index, t, mode):
    date = (t//DAY-(2 if mode == "Lag48" else 1))*DAY
    return date, index.get(date)


def permitted(mode, up, mood, edge):
    if mode == "Base":
        return True
    if mode == "Funding":
        return edge >= 0
    if mood is None:
        return False
    if mode == "WithMood":
        return mood >= 60 if up else mood <= 40
    against = mood <= 40 if up else mood >= 60
    return against and (mode == "Against" or edge >= 0)


class Sentiment(Liquidity):
    def enter(self, rows, orders, t):
        if not orders:
            return
        date, mood = lagged(self.index, t, self.phase)
        selected = []
        for score, l, s in orders:
            edge = self.data[s].paid-self.data[l].paid
            if permitted(self.phase, self.data[l].change >= .03, mood, edge):
                selected.append((score, l, s))
        n = len(self.positions)
        super().enter(rows, selected, t)
        for p in self.positions[n:]:
            self.entries[p.long, p.short].update(index_ms=date, alternative_me_fng=mood,
                                                 rate_l=self.data[p.long].paid,
                                                 rate_s=self.data[p.short].paid)


def main(index, *, periods=PERIODS, dest=DEST):
    universe = manifest()
    results = []
    for period, start, stop in periods:
        books = [Sentiment(mode, bp) for mode in MODES for bp in (20, 30)]
        for b in books:
            b.index = index
        tails = {}
        for i, m in enumerate(MONTHS):
            end = min(epoch(MONTHS[i+1]), stop) if i+1 < len(MONTHS) else stop
            begin = max(epoch(m), start)
            if begin >= end:
                continue
            streams, next_tails, signals = {}, {}, {}
            for c in universe[m]:
                x = market(c, m, end)
                h = x[["open", "close", "volume", "fresh", "rate"]]
                if c in tails:
                    h = pd.concat([tails[c], h])
                next_tails[c] = h.tail(LOOKBACK).copy()
                f = feature(h).loc[begin:].copy()
                attach_rates(f, h.rate)
                for r in f[f.index % (4*HOUR) == 0].itertuples():
                    signals.setdefault(r.Index, {})[c] = r
                streams[c] = iter(x.loc[begin:].itertuples(index=False))
            tails = next_tails
            for t in range(begin, end, STEP):
                rows = {c: next(stream) for c, stream in streams.items()}
                orders = ()
                if t in signals and t+STEP < end:
                    data = {c: r for c, r in signals[t].items() if rows[c].fresh}
                    bands = groups(data)
                    if bands:
                        cutoff = (data[bands["High"][-1]].impact+data[bands["Low"][0]].impact)/2
                        for b in books:
                            b.data, b.cutoff = data, cutoff
                        orders = offers(data, bands["Low"], False)
                for b in books:
                    b.step(rows, orders, t, rows if t+STEP == end else ())
            print(m, [len(b.log) for b in books], flush=True)
        results.extend((period, start, b) for b in books)
    save(results, dest)


def attach_rates(frame, rates):
    # Assigning a nonempty Series to an empty frame would create phantom candidates.
    frame["paid"] = settled(rates).reindex(frame.index)


def settled(rates):
    return rates.rolling(DAY//STEP).sum().shift().round(10)


if __name__ == "__main__":
    import sys
    DEST.mkdir(exist_ok=True, parents=True)
    path = DEST/"alternative_me.csv"
    main(extract(sys.argv[1], path) if len(sys.argv) > 1 else snapshot(path))
